export function isInternalSourceHost(hostname: string) {
  const host = hostname.toLowerCase().replace(/\.$/, '');
  return host === 'postupashkin.ru' || host.endsWith('.postupashkin.ru');
}

// Keep import provenance in the API. Only expose links used as public source references.
export function publicSourceUrl(value: string | null | undefined) {
  if (!value) return null;
  try {
    return isInternalSourceHost(new URL(value).hostname) ? null : value;
  } catch {
    return null;
  }
}
