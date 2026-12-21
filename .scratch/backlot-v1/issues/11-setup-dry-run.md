# 11: Setup dry run: machine check and install plan

**What to build:** Setup can run in dry-run mode: it checks the Mac (Apple Silicon, memory, free disk, macOS version), recommends the images or full profile, and prints the plan: what will be installed, which models are already present, which licenses are missing, and the total download size and disk space. Nothing is downloaded or changed.

**Blocked by:** 01

**Status:** ready-for-agent

Spec: `.scratch/backlot-v1/spec.md`

- [ ] A non-Apple-Silicon machine gets a clear message that v1 needs Apple Silicon
- [ ] 16 GB machines are recommended the images profile; 32 GB and up the full profile
- [ ] The plan lists each model with its size and whether it is already present
- [ ] Missing gated-model access is listed with the license page to visit
- [ ] Dry run changes nothing on disk
- [ ] Tests run the dry run against fake machine facts and a fake model folder and assert the plan
- [ ] Platform checks live in one place so other platforms can be added later
