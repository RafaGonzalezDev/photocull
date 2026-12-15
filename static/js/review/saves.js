import { postReview } from "../api/reviews.js";

// All three mutations rewrite feedback.json. Serialize them, and keep failed
// requests in order so a retry never overwrites a newer edit with an older one.
export function createSaveQueue(onStatus, onError) {
  const pending = [];
  let writing;

  async function drain() {
    onStatus("Saving…");
    try {
      while (pending.length) {
        const { path, body } = pending[0];
        await postReview(path, body);
        pending.shift();
      }
      onStatus("Saved");
      return true;
    } catch {
      onStatus("Not saved");
      onError(flush);
      return false;
    } finally {
      writing = null;
    }
  }

  function flush() {
    if (!pending.length) return true;
    writing ??= drain();
    return writing;
  }

  function save(path, body) {
    // Only the last full selection snapshot matters between two other edits.
    if (pending.length > 1 && path === "/api/save" && pending.at(-1).path === path) {
      pending.pop();
    }
    pending.push({ path, body });
    return flush();
  }

  return { save, flush, isPending: () => pending.length > 0 };
}
