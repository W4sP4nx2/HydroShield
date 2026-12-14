import type { Case, Focus, scores } from "./tools/index.js";

function group(title: string, items: string[]) {
  return [title, ...items.map((item, n) => (n === items.length - 1 ? "  └─ " : "  ├─ ") + item)].join("\n");
}

export function queueView(items: Case[]) {
  return group("Intake queue · synthetic", items.map((item) =>
    item.id + "   " + item.state + "   ·   " + item.title));
}

export function reviewView(item: Case, focus: Focus & {mode: string}) {
  return [
    group(item.id + "   " + item.state, [
      item.readings.map(([time, value]) => time + "  " + value).join("   /   "),
      item.quality, item.lab, item.why,
    ]),
    group(focus.mode, [focus.title, focus.why]),
    group("Human review", [item.next, item.owner]),
  ].join("\n\n");
}

const pct = (v: number) => (v * 100).toFixed(2) + "%";

export function scoreView(data: Awaited<ReturnType<typeof scores>>) {
  const {camera, optical} = data;
  const methods = [
    ["MNDWI", optical.MNDWI],
    ["Decoder only", optical.decoder],
    ["SegFormer-B0 LoRA", optical.lora],
  ] as const;
  return [
    group("Satellite · 67 chips from one US event", [
      ...methods.map(([name, result]) =>
        name + "   " + pct(result.water_iou) + " water IoU   " +
        pct(result.mean_boundary_f1) + " boundary F1"),
      "LoRA remains offline. The spectral control led on both measures.",
    ]),
    group("Camera · " + camera.frames + " Lake St. Moritz frames", [
      "Published SegFormer-B0   " + pct(camera.water_iou) + " water IoU   " + pct(camera.pixel_accuracy) + " pixel accuracy",
      "Separate reference study. Supervised camera training awaits human review.",
    ]),
  ].join("\n\n");
}

