// Inline SVG flags for country names. Plain browser script, no modules.
// Usage: flagSvg('NL') returns a <span class="flag"> wrapping the SVG, or '' if unknown.
window.FLAGS = {
  NL: '<svg class="flag-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 30 20"><rect width="30" height="6.67" fill="#AE1C28"/><rect y="6.67" width="30" height="6.66" fill="#FFFFFF"/><rect y="13.33" width="30" height="6.67" fill="#21468B"/></svg>',
  BE: '<svg class="flag-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 30 20"><rect width="10" height="20" fill="#000000"/><rect x="10" width="10" height="20" fill="#FDDA24"/><rect x="20" width="10" height="20" fill="#EF3340"/></svg>',
  DE: '<svg class="flag-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 30 20"><rect width="30" height="6.67" fill="#000000"/><rect y="6.67" width="30" height="6.66" fill="#DD0000"/><rect y="13.33" width="30" height="6.67" fill="#FFCE00"/></svg>',
  LU: '<svg class="flag-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 30 20"><rect width="30" height="6.67" fill="#EF3340"/><rect y="6.67" width="30" height="6.66" fill="#FFFFFF"/><rect y="13.33" width="30" height="6.67" fill="#00A1DE"/></svg>',
  FR: '<svg class="flag-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 30 20"><rect width="10" height="20" fill="#002395"/><rect x="10" width="10" height="20" fill="#FFFFFF"/><rect x="20" width="10" height="20" fill="#ED2939"/></svg>',
  AT: '<svg class="flag-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 30 20"><rect width="30" height="6.67" fill="#ED2939"/><rect y="6.67" width="30" height="6.66" fill="#FFFFFF"/><rect y="13.33" width="30" height="6.67" fill="#ED2939"/></svg>',
  CH: '<svg class="flag-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 30 20"><rect width="30" height="20" fill="#FF0000"/><rect x="13" y="4" width="4" height="12" fill="#FFFFFF"/><rect x="9" y="8" width="12" height="4" fill="#FFFFFF"/></svg>',
  IT: '<svg class="flag-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 30 20"><rect width="10" height="20" fill="#009246"/><rect x="10" width="10" height="20" fill="#FFFFFF"/><rect x="20" width="10" height="20" fill="#CE2B37"/></svg>',
  ES: '<svg class="flag-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 30 20"><rect width="30" height="5" fill="#AA151B"/><rect y="5" width="30" height="10" fill="#F1BF00"/><rect y="15" width="30" height="5" fill="#AA151B"/></svg>',
  GB: '<svg class="flag-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 30 20"><rect width="30" height="20" fill="#012169"/><path d="M0 0L30 20M30 0L0 20" stroke="#FFFFFF" stroke-width="4"/><path d="M0 0L30 20M30 0L0 20" stroke="#C8102E" stroke-width="2.67"/><rect x="11.67" width="6.66" height="20" fill="#FFFFFF"/><rect y="6.67" width="30" height="6.66" fill="#FFFFFF"/><rect x="13" width="4" height="20" fill="#C8102E"/><rect y="8" width="30" height="4" fill="#C8102E"/></svg>'
};

// Returns the flag markup for an ISO country code, or '' when unknown.
window.flagSvg = (iso) => FLAGS[iso] ? '<span class="flag" aria-hidden="true">' + FLAGS[iso] + '</span>' : '';
