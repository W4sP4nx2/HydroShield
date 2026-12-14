import { readFile } from "node:fs/promises";
import { z } from "zod";
import worker, { reviewOptions } from "../../../site/worker.js";

const id = z.enum(["INTAKE-01", "INTAKE-02"]);
const record = z.object({
  id, title: z.string(), state: z.string(), quality: z.string(),
  lab: z.string(), next: z.string(), why: z.string(), owner: z.string(),
  readings: z.array(z.tuple([z.string(), z.string()])),
});
const focus = z.object({title: z.string(), why: z.string()});
export type Case = z.infer<typeof record>;
export type Focus = z.infer<typeof focus>;

type Payload = {action: "demo"} | {action: "review"; caseId: Case["id"]};

async function demo(body: Payload): Promise<unknown> {
  // Dispatch directly in memory. No network, hosted identity or secrets.
  const request = new Request("https://hydroshield.invalid/api/demo", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(body),
  });
  const response = await worker.fetch(request, {});
  if (!response.ok) throw new Error("Demo unavailable");
  return response.json();
}

export async function queue(): Promise<Case[]> {
  return z.object({cases: z.array(record).length(2)}).parse(await demo({action: "demo"})).cases;
}

export async function review(caseId: Case["id"]) {
  id.parse(caseId);
  const result = z.object({case: record, focus}).parse(await demo({action: "review", caseId}));
  if (result.case.id !== caseId) throw new Error("Case mismatch");
  const options = z.record(z.string(), focus).parse(reviewOptions(caseId));
  return {record: result.case, fallback: result.focus, options};
}

const pct = z.number().min(0).max(1);
const satellite = z.object({water_iou: pct, mean_boundary_f1: pct});
const optical = z.object({
  deployment_enabled: z.literal(false),
  methods: z.object({MNDWI: satellite, lora: satellite, decoder: satellite}),
});
const camera = z.object({
  deployment_authorized: z.literal(false),
  photi_pooled: z.object({frames: z.literal(2096), pixel_accuracy: pct, water_iou: pct}),
});

export async function scores() {
  const root = new URL("../../../../tests/fixtures/", import.meta.url);
  const first = await readFile(new URL("optical/scores.json", root), "utf8");
  const second = await readFile(new URL("segformer_example.json", root), "utf8");
  return {
    optical: optical.parse(JSON.parse(first)).methods,
    camera: camera.parse(JSON.parse(second)).photi_pooled,
  };
}

