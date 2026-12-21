# 15: Measure memory per profile and recalibrate estimates

**What to build:** Measure on the Creator's 48 GB Mac the real peak memory of each profile (images; full, including Director and the planner) and the real time of each step, then recalibrate the time estimates (reference frames take about 2 min, not the 75 s assumed). Uses the full models: ask the Creator before each GPU run.

**Blocked by:** 10

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [ ] Peak memory recorded for an image Generation, a video Shot, a Director Shot and a plan
- [ ] Estimates for Director, video and Extend match measured times within about 20 percent
- [ ] Results written into the handoff for the README tiers
- [ ] The Creator approved each real-model run
