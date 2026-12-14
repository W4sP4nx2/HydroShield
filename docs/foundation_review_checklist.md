# Foundation review checklist

Status: automated verification complete; independent human review pending.

An independent reviewer should verify the following before the Kaggle data audit is treated as release evidence.

- [ ] The public dataset license record is accurate and permits the intended use.
- [ ] MaSTr1325 and FloodNet source-label meanings match `configs/data_contract.yaml`.
- [ ] The ADE labels `water`, `sea`, `river`, and `lake` are the intended zero-shot mapping for the checkpoint revision.
- [ ] FloodNet flooded-road/building classes should remain non-water for this task, or the mapping is revised with documented rationale.
- [ ] `group_id` represents a real capture sequence or site and does not create a random-frame split.
- [ ] The three-pixel boundary tolerance is justified at the frozen evaluation resolution.
- [ ] A fixed panel and the worst masks are visually inspected alongside aggregate metrics.
- [ ] The ONNX artifact has fixed input shape and exactly the named `logits` and `embedding` outputs.
- [ ] Parity tolerance is derived from the chosen export precision, not copied from a proposal.
- [ ] The edge runtime remains free of PyTorch and Transformers.
- [ ] No metric from synthetic unit fixtures is presented as model quality.

Automated checks presently cover schema failures, mask mapping, split leakage, exact duplicate leakage, overlap metrics, boundary tolerance, waterline misses, ECE, conformal review rates, output parity, training tensors, finite gradients, trivial baselines, and the two-output wrapper.
