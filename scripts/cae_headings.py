import re
from html import unescape
from xml.etree.ElementTree import Element

from markdown.extensions import Extension
from markdown.treeprocessors import Treeprocessor


OUTLINE_LABELS = {'本节内容', 'in this section'}
CALLOUT_LABELS = {
    '注意', '注', '提示', '警告', '附加信息', '其他信息', '补充信息', '相关信息',
    'note', 'notes', 'tip', 'warning', 'additional information', 'other information',
}
FORMAT_LABELS = {'png', 'svg', 'tiff', 'postscript', '封装的 postscript', 'encapsulated postscript'}
INTERACTION_LABELS = {
    'ok', 'apply', 'defaults', 'cancel', 'continue', 'dismiss',
    'created', 'computed', 'modified', 'propagated', 'deactivated', 'n/a',
    'built into base state', 'propagated from base state', 'deactivated from base state', 'built into modes',
    'movie mode', 'decrease abaqus sensitivity', 'increase abaqus sensitivity', 'reset abaqus sensitivity',
    'auto-fit', 'keep in view', 'zoom to cursor', 'wireframe/shaded', 'perspective', 'manipulate layers',
    'page up', 'page down', 'set rotation center', 'clear rotation center', 'set view center',
    '黑白', '灰度', '彩色', 'black and white', 'grayscale', 'color',
    '全部', '单元', '面', '边', '顶点', '节点', '基准', '特征', '参考点',
    'all', 'cells', 'faces', 'edges', 'vertices', 'elements', 'nodes', 'datums', 'features', 'reference points',
    '矩形', '圆形', '多边形', 'rectangle', 'circle', 'polygon',
    '内部', '内部和交叉', '交叉', '外部和交叉', '外部',
    'inside', 'inside and crossing', 'crossing', 'outside and crossing', 'outside',
    '按角度选择', '按特征边选择', '按限制角', '按层', '按解析', '单独选择',
    'by angle', 'by feature edge', 'by limiting angle', 'by layer', 'by analytic', 'individually', 'ref points',
    '快速（线框）', '保持原样', 'fast (wireframe)', 'as is',
    '可用页面大小', '方向', '宽高比', '适合页面', '使用屏幕上的大小', '使用设置',
    'available page size', 'orientation', 'aspect ratio', 'fit to page', 'use size on screen', 'use settings',
    '所有视口或当前视口', '视口装饰', '视口背景', '视口罗盘',
    'all or current viewports', 'viewport decorations', 'viewport backgrounds', 'viewport compass',
    'black&white', 'greyscale', 'printer', 'file', 'file name', 'select',
    '单位', '质量', '日期和徽标', '日期和标志', '图像大小', '页边距',
    'units', 'quality', 'date and logo', 'image size', 'margins', 'paper size',
    'text rendering', 'resolution', 'image format', 'shading quality',
}
LIST_LABELS = {'appendix': {'delete', 'dependencies'}, 'interacting': INTERACTION_LABELS}
HEADING_TAGS = {'h2', 'h3', 'h4', 'h5', 'h6'}
CAPTION = re.compile(r'^(?:图|表|figure\s+|table\s+)\s*\d+(?:[.\-]\d+)*(?:\s*[:：.]|$)')
INSTRUCTION = re.compile(r'^\d+[.、)]\s*(?:单击|点击|选择|输入|在|click\b|select\b|enter\b|from\b|toggle\b|when\b)')


def demote(node, outline):
    label = Element('strong')
    label.text, node.text = node.text, None
    for child in list(node):
        node.remove(child)
        if child.tag != 'a' or 'headerlink' not in child.get('class', '').split():
            label.append(child)
    node.append(label)
    node.tag = 'p'
    class_name = 'cae-outline-label' if outline else 'cae-inline-label'
    node.set('class', ' '.join(filter(None, (node.get('class'), class_name))))


class CaeHeadingLabels(Treeprocessor):
    def __init__(self, md, chapter):
        super().__init__(md)
        self.chapter_labels = LIST_LABELS.get(chapter, set())

    def run(self, root):
        # 在目录扩展分配锚点后处理，原有链接仍指向正文中的相同位置。
        nodes = {node.get('id'): node for node in root.iter() if node.tag in HEADING_TAGS}
        list_headings = {node for item in root.iter('li') for node in item.iter() if node.tag in HEADING_TAGS}

        def filter_toc(tokens):
            for token in tokens:
                token['children'] = list(filter_toc(token['children']))
                node = nodes.get(token['id'])
                title = ' '.join(unescape(token['name']).split()).rstrip(' :：').casefold()
                outline = title in OUTLINE_LABELS
                option_name = re.split(r'[(（]', title, maxsplit=1)[0].rstrip()
                if node is not None and (
                    outline or title in CALLOUT_LABELS or title in FORMAT_LABELS or option_name in self.chapter_labels
                    or node in list_headings or CAPTION.match(title) or INSTRUCTION.match(title)
                    or (not title and node.find('.//img') is not None)
                ):
                    demote(node, outline)
                    yield from token['children']
                else:
                    yield token

        self.md.toc_tokens = list(filter_toc(self.md.toc_tokens))


class CaeHeadingExtension(Extension):
    def __init__(self, chapter):
        super().__init__()
        self.chapter = chapter

    def extendMarkdown(self, md):
        md.treeprocessors.register(CaeHeadingLabels(md, self.chapter), 'cae_heading_labels', 4)
