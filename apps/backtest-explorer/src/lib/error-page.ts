/** Fixed local error output; never interpolate saved evidence or exception text. */
export function renderErrorPage(): string {
  return '<!doctype html><html lang="en"><meta charset="utf-8"><title>View unavailable</title><body><h1>Explorer view unavailable</h1><p>The fictional evidence view could not be admitted.</p></body></html>';
}
