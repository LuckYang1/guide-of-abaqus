(() => {
  const redirects = document.querySelectorAll('[data-cae-anchor]');
  if (!redirects.length) return;

  const destinations = new Map(Array.from(redirects, link => [link.dataset.caeAnchor, link]));
  function redirectToSection() {
    const fragment = location.hash.slice(1);
    if (!fragment) return;

    let anchor;
    try {
      anchor = decodeURIComponent(fragment);
    } catch (error) {
      if (error instanceof URIError) return;
      throw error;
    }
    const link = destinations.get(anchor);
    if (link) {
      const target = new URL(link.href);
      target.search = location.search;
      location.replace(target.href);
    }
  }

  window.addEventListener('hashchange', redirectToSection);
  redirectToSection();
})();
