/** popstate can restore the old page's scroll *after* the dialog closes.
 * Leave that position alone unless the reader moved to another game. */
export function focusGame(
  button: HTMLButtonElement | null | undefined,
  moved = true,
) {
  if (!button) return;
  button.focus({ preventScroll: true });
  if (moved)
    requestAnimationFrame(() => {
      if (button.isConnected && document.activeElement === button)
        button.scrollIntoView?.({ block: "center", inline: "nearest" });
    });
}
