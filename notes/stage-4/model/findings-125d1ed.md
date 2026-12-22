# Stage 4 model comparison on candidate 125d1ed

Named candidate: `125d1ed7d0ba88b27d5ab124570d935254ebcc8c`.
`git diff --stat efa49b0 125d1ed -- stage-4` shows only `stage-4/RUN.md | 16 +++++++++++++---`
(13 insertions, 3 deletions); no product code changed. The full HTTP comparison on that
identical stage-4 tree is recorded in `findings-efa49b0.md` and `checks/modeler-s4-efa49b0/`:
seeds 1-50 all match, 376 steps each (18,800 comparisons). A follow-up seed-1 probe with the
R50 refusal-order test added (377 steps) also matched, and model-vs-model seeds 1-2 pass with
the same 377-step driver. No divergence on the named candidate.
