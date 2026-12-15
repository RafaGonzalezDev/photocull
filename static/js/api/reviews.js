import { getJson, post } from "./client.js";

let folder = new URLSearchParams(location.search).get("run");

export function reviewUrl(path) {
  return folder ? path + "?run=" + encodeURIComponent(folder) : path;
}

export async function getReview() {
  const review = await getJson(reviewUrl("/api/data"));
  folder = review.folder ?? folder;
  return review;
}

export const postReview = (path, body) => post(reviewUrl(path), body);
export const selectRun = (run) => post("/api/select", { run });
