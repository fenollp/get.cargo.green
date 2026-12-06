/* Material's theme toggle writes the choice where the landing page reads it, so both agree. */
new MutationObserver(() => {
  const scheme = document.body.getAttribute('data-md-color-scheme');
  try { localStorage.setItem('theme', scheme === 'default' ? 'light' : 'dark'); } catch (e) {}
}).observe(document.body, { attributes: true, attributeFilter: ['data-md-color-scheme'] });

/* The header turns to glass once the page scrolls, as on the landing page (assets/app.js). */
{
  const header = document.querySelector('.md-header');
  const onScroll = () => header.classList.toggle('gh--scrolled', window.scrollY > 12);
  addEventListener('scroll', onScroll, { passive: true });
  onScroll();
}
