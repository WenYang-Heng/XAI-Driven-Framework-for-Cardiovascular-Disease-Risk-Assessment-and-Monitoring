/**
 * Scrolling over `panel` never moves the page behind it: not at the end of a list, and not over parts that don't scroll
 * (header, text box). CSS overscroll-behavior alone only covers areas that have something to scroll. Returns the clean-up.
 */
export function keepScrollInside(panel: HTMLElement) {
  /** Something between the pointer and the panel's edge that can still move this way. With no direction: that can move at all. */
  const canScroll = (target: EventTarget | null, x: number, y: number) => {
    for (let node = target instanceof Element ? target : null; node && panel.contains(node); node = node.parentElement) {
      const style = getComputedStyle(node);
      const room = node.scrollHeight - node.clientHeight;
      if (/auto|scroll/.test(style.overflowY) && room > 0 && (y === 0 ? x === 0 : y < 0 ? node.scrollTop > 0 : node.scrollTop < room - 1)) return true;
      const side = node.scrollWidth - node.clientWidth;
      if (/auto|scroll/.test(style.overflowX) && side > 0 && (x === 0 ? y === 0 : x < 0 ? node.scrollLeft > 0 : node.scrollLeft < side - 1)) return true;
    }
    return false;
  };
  const onWheel = (event: WheelEvent) => {
    if (!event.ctrlKey && !canScroll(event.target, event.deltaX, event.deltaY)) event.preventDefault(); // ctrl + wheel zooms
  };
  const onTouchMove = (event: TouchEvent) => {
    if (event.touches.length === 1 && event.cancelable && !canScroll(event.target, 0, 0)) event.preventDefault();
  };
  // React attaches these as passive listeners, which cannot stop the page.
  panel.addEventListener("wheel", onWheel, { passive: false });
  panel.addEventListener("touchmove", onTouchMove, { passive: false });
  return () => {
    panel.removeEventListener("wheel", onWheel);
    panel.removeEventListener("touchmove", onTouchMove);
  };
}
