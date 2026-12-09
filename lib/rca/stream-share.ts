// Client-safe, no imports: the reference count behind a page's one shared live stream.

export type StreamShare = {
  /** Registers one subscriber. The first one opens the socket; the returned function leaves again (a second call does nothing). */
  acquire: () => () => void;
  subscribers: () => number;
};

/**
 * Counts who is listening to the page's stream. `open` starts the socket and returns the function that closes it: it runs
 * when the first subscriber arrives and its closer when the last one leaves, however many components listen in between.
 */
export function createStreamShare(open: () => () => void): StreamShare {
  let count = 0;
  let close: (() => void) | null = null;

  return {
    acquire() {
      count += 1;
      if (count === 1) close = open();
      let left = false;
      return () => {
        if (left) return;
        left = true;
        count -= 1;
        if (count === 0) {
          const closer = close;
          close = null;
          closer?.();
        }
      };
    },
    subscribers: () => count,
  };
}
