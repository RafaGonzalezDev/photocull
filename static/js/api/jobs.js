import { getJson, post } from "./client.js";

export const getHome = () => getJson("/api/home");
export const startJob = (body) => post("/api/start", body);
export const stopJob = () => post("/api/stop");
