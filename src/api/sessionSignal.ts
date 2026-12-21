/** Tells the page that the server no longer accepts its session, wherever the refused request came from. */
const target = new EventTarget();

export const sessionEnded = {
  notify(): void {
    target.dispatchEvent(new Event('ended'));
  },
  subscribe(listener: () => void): () => void {
    target.addEventListener('ended', listener);
    return () => target.removeEventListener('ended', listener);
  },
};
