// The MkDocs theme renders its mobile contents toggle as an icon-only button.
const contentsToggle = document.querySelector('.bs-sidebar button[data-bs-target="#toc-collapse"]');
if (contentsToggle) {
  contentsToggle.setAttribute('aria-label', 'Table of contents');
  contentsToggle.setAttribute('aria-controls', 'toc-collapse');
  contentsToggle.setAttribute('aria-expanded', 'false');
}

// Long source lines scroll within a keyboard-focusable listing.
document.querySelectorAll('.mkdocstrings-source > .codehilite').forEach((listing) => {
  listing.tabIndex = 0;
  listing.setAttribute('role', 'region');
  listing.setAttribute('aria-label', 'Source code');
});
