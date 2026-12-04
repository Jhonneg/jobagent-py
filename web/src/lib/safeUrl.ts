/** Only https links are ever rendered: a `javascript:` or `http:` URL from a posting must never become a link. */
export function safeUrl(url: string | null | undefined): string | undefined {
  return url && url.startsWith('https://') ? url : undefined
}
