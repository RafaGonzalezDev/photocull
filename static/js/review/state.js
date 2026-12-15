export let data;
export let photos;
export const byFile = new Map();

export function setReview(review) {
  data = review;
  data.comments ??= {};
  byFile.clear();
  for (const group of data.groups) {
    const single = group.kind === "standalone";
    for (const photo of group.photos) {
      photo.note = group.note;
      photo.noteKey = single ? photo.file : group.id;
      photo.where = single ? "Standalone" : `${group.id} · ${photo.label}`;
      photo.best = photo.best_marked ?? photo.best;
      byFile.set(photo.file, photo);
    }
  }
  photos = Array.from(byFile.values()).sort((a, b) => a.time.localeCompare(b.time));
}
