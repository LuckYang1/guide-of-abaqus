from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from posixpath import dirname, relpath
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit

import yaml
from bs4 import BeautifulSoup, Tag
from mkdocs.exceptions import PluginError
from mkdocs.plugins import event_priority
from mkdocs.structure.files import File
from mkdocs.structure.pages import Page
from mkdocs.structure.toc import get_toc

from cae_headings import CaeHeadingExtension


HEADING_TAGS = {f'h{level}' for level in range(1, 7)}
SECTIONS_FILE = Path(__file__).with_name('cae-sections.yml')


@dataclass
class ChapterPage:
    file: File
    title: str
    body: Tag
    toc: list = field(default_factory=list)
    children: list = field(default_factory=list)

    def navigation(self):
        entry = {self.title: self.file.src_uri}
        if not self.children:
            return entry
        return {self.title: [entry, *(child.navigation() for child in self.children)]}


def section_file(config, chapter, slug):
    source = PurePosixPath(chapter.src_uri)
    return File.generated(config, (source.parent / source.stem / slug / 'index.md').as_posix(), content='')


def section_tree(entries, config, chapter, anchors, language, boundaries):
    pages = []
    for zh, en, *children in entries:
        anchor = en if language == 'en' else zh
        if anchor is None:
            continue
        heading = anchors.get(anchor)
        if heading is None or heading.name not in HEADING_TAGS or heading.parent.name != '[document]':
            raise PluginError(f'{chapter.src_uri} 的拆分位置 #{anchor} 需要指向正文顶层标题')
        slug = 'main-window' if en == 'the-abaquscae-main-window' else en
        file = section_file(config, chapter, slug)
        file.locale = chapter.locale
        file.locale_alternate_of = chapter.locale_alternate_of
        file.alternates = {language: file}
        for locale, alternate in chapter.alternates.items():
            if locale != language:
                translated_anchor = en if locale == 'en' else zh
                file.alternates[locale] = section_file(config, alternate, slug) if translated_anchor else alternate
        title = heading.get_text().removesuffix('¶').strip()
        page = ChapterPage(file, title, BeautifulSoup('', 'html.parser'))
        boundaries[id(heading)] = page
        if children:
            page.children = section_tree(children[0], config, chapter, anchors, language, boundaries)
        pages.append(page)
    return pages


def toc_entries(entries, ids, title_id):
    for entry in entries:
        children = list(toc_entries(entry.children, ids, title_id))
        if entry.id in ids and entry.id != title_id:
            yield {'id': entry.id, 'name': entry.title, 'level': max(2, entry.level), 'children': children}
        else:
            yield from children


def split_chapter(file, entries, config, files, language):
    source = Page(None, file, config)
    source.read_source(config)
    render_config = config.copy()
    render_config.markdown_extensions = [*config.markdown_extensions, CaeHeadingExtension(PurePosixPath(file.src_uri).stem)]
    source.render(render_config, files)
    body = BeautifulSoup(source.content, 'html.parser')
    anchors = {tag['id']: tag for tag in body.select('[id]')}
    boundaries = {}
    chapter = ChapterPage(file, source.title, BeautifulSoup('', 'html.parser'))
    chapter.children = section_tree(entries, config, file, anchors, language, boundaries)

    current = chapter
    pages = [chapter]
    for node in list(body.contents):
        page = boundaries.get(id(node))
        if page is not None:
            current = page
            pages.append(page)
            node.name = 'h1'
        current.body.append(node)

    destinations = {}
    for page in pages:
        ids = {node['id'] for node in page.body.select('[id]')}
        destinations.update(dict.fromkeys(ids, page.file.url))
        title = page.body.find('h1')
        top_level = title.get('id') if title else None
        page.toc = list(toc_entries(source.toc, ids, top_level))
    return chapter, pages, destinations


def relative_url(target, source):
    if target == source:
        return ''
    path = relpath(target or '.', dirname(source) or '.')
    return path.rstrip('/') + '/' if not target or target.endswith('/') else path


def rewrite_links(body, original, destination, destinations):
    for node in body.select('[href], [src], [poster]'):
        for attribute in ('href', 'src', 'poster'):
            if not node.has_attr(attribute):
                continue
            value = node[attribute]
            parts = urlsplit(value)
            if not value or parts.scheme or parts.netloc or parts.path.startswith('/'):
                continue
            path = urlsplit(urljoin('/' + original, value)).path.lstrip('/')
            if attribute == 'href' and parts.fragment:
                path = destinations.get(path, {}).get(unquote(parts.fragment), path)
            node[attribute] = urlunsplit(('', '', relative_url(path, destination), parts.query, parts.fragment)) or './'


def add_page_links(page):
    if not page.children:
        return
    existing = {urlsplit(link['href']).path for link in page.body.select('a[href]')}
    links = page.body.new_tag('ul')
    for child in page.children:
        href = relative_url(child.file.url, page.file.url)
        if href in existing:
            continue
        item = page.body.new_tag('li')
        link = page.body.new_tag('a', href=href)
        link.string = child.title
        item.append(link)
        links.append(item)
    if links.contents:
        page.body.append(links)


def set_navigation(items, chapters, language):
    for index, item in enumerate(items):
        if isinstance(item, dict):
            for label, target in item.items():
                if isinstance(target, list):
                    set_navigation(target, chapters, language)
                elif target in chapters:
                    chapter = chapters[target]
                    if language == 'zh':
                        chapter.title = label
                    items[index] = chapter.navigation()


@event_priority(-110)
def on_files(files, config):
    # 每种语言完成文件路径转换后，分别生成该语言的小节页面。
    i18n = config.plugins['i18n']
    language = i18n.current_language
    sections = yaml.safe_load(SECTIONS_FILE.read_text(encoding='utf-8'))
    chapters = {}
    chapter_pages = {}
    destinations = {}
    for name, entries in sections.items():
        source = f'cae/{name}.md'
        file = files.get_file_from_path(source)
        chapter, pages, anchors = split_chapter(file, entries, config, files, language)
        chapters[source] = chapter
        chapter_pages[file.url] = pages
        destinations[file.url] = anchors
        for page in pages[1:]:
            files.append(page.file)
            i18n.i18n_files_per_language[language].append(page.file)

    for original, pages in chapter_pages.items():
        for page in pages:
            rewrite_links(page.body, original, page.file.url, destinations)
            add_page_links(page)
            page.file.cae_page = page
            page.file.cae_chapter = pages[0].file
        chapter = pages[0]
        redirects = chapter.body.new_tag('div', hidden=True)
        for anchor, target in destinations[original].items():
            if target != original:
                link = chapter.body.new_tag('a', href=f'{relative_url(target, original)}#{quote(anchor)}')
                link['data-cae-anchor'] = anchor
                redirects.append(link)
        chapter.body.append(redirects)

    files.cae_original_nav = config.nav
    config.nav = deepcopy(config.nav)
    set_navigation(config.nav, chapters, language)
    for chapter in chapters.values():
        # 让 Material 将章节入口作为可点击的分组标题，保留已计算的输出路径。
        chapter.file.name = 'index'


@event_priority(100)
def on_nav(nav, config, files):
    config.nav = files.cae_original_nav


def on_page_markdown(markdown, *, page, config, files):
    if hasattr(page.file, 'cae_page'):
        return ''


@event_priority(100)
def on_page_content(html, *, page, config, files):
    section = getattr(page.file, 'cae_page', None)
    if section is not None:
        page.toc = get_toc(section.toc)
        page.present_anchor_ids = {node['id'] for node in section.body.select('[id]')}
        if page.file is not page.file.cae_chapter:
            page.edit_url = page.file.cae_chapter.page.edit_url
        return section.body.decode(formatter='minimal')


def on_page_context(context, *, page, config, nav):
    if PurePosixPath(page.file.src_uri).parts[0:1] == ('en',):
        source = PurePosixPath(page.file.src_uri).relative_to('en')
    else:
        source = PurePosixPath(page.file.src_uri)
    if source.parts[0] == 'cae':
        page_config = config.copy()
        page_config.theme = dict(config.theme)
        features = [feature for feature in config.theme['features'] if feature not in {'navigation.expand', 'navigation.sections'}]
        page_config.theme['features'] = [*features, 'navigation.indexes']
        context['config'] = page_config
