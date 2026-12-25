# Spec: Film craft (make a Film's Shots hold together and behave like the real world)

Status: ready-for-agent (triaged 2026-12-24; each ticket carries its own status and note)

Scope and vocabulary come from `CONTEXT.md` and ADRs 0003 and 0004. Terms in **bold** are glossary terms. Written 2026-12-24 by the session that added the image and video Models, at the owner's request, for the Film session to evaluate. Nothing here is built.

## Problem Statement

The owner's words on 2026-12-24: the Films "are so bad", with "obvious inconsistencies with real life expectations", and read as AI slop. His guess was that hardware limits the models and the process is fine. The evidence below says the hardware ceiling is real but is not the whole cause.

## Evidence

With the owner's permission I read the plans and eight frames spread across each of his four finished **Films** (all the fox and lantern tests, LTX-2.5, 480p, Preview), and I made two more on Wan 2.2 DaSiWa. I did not watch them in motion or hear them.

| Film | What the frames show | Likely cause |
|---|---|---|
| Timing test (6455d5b8, 2 Shots, before tickets 02, 03, 09) | A second lantern on the ground while the fox holds one. Shot 2: a differently drawn fox, the lantern hanging in the air, the fox sinking out of frame. | Video model (duplicate, floating object). Shot 2's first frame does not match where Shot 1 ended. |
| Timing test 2 (73ec129b, 2 Shots, after those tickets) | Shot 1 is good: a real fox on four legs sniffing toward the lantern. Shot 2 hardly moves: the fox stands facing the camera, the action never happens. | The action asks for something that body cannot do ("lifts the lantern with its nose") and stacks its consequence on top ("causing the trees behind it to ignite in a soft wave"). The video model froze. |
| One shot test (cd12fc9b, 1 Shot of 8 s) | A fox on its hind legs holding a lantern in its paws; its body and face change shape from frame to frame. | The cast spec itself said "standing on hind legs holding a wooden lantern" (written before the at-rest rule). Warping is the video model at Preview. |
| One shot test 2 (0e6236b1, 1 Shot of 8 s) | The fox walks about sniffing the snow and never reaches the lantern, which then lights by itself. | The action was three timed beats ("0-2s", "2-5s", "5-7s"). LTX-2.5 at Preview did not follow the timeline: the effect happened without its cause. |
| DaSiWa film check (b982c568, 2 Shots, Wan 2.2 DaSiWa, 320p) | A lighthouse keeper climbs the stairs, then stands at the top with the lantern. The same man in both Shots; each Shot does its one action. | A person doing one plain action per Shot, on a model that follows start frames closely. One Film, small size: a hint, not proof. |

A like-for-like run (the Timing test prompt on Wan 2.2 DaSiWa at 480p) was started on 2026-12-24; see ticket 01 for its result.

What this says:

- **The video model at Preview is a real limit.** LTX-2.5 at Preview does not carry out a sequence. It freezes, warps, or keeps the effect and drops the cause. No Film has been tried at Final or above 480p.
- **Some "not like real life" is written into the plan.** An action a body cannot do, or an action plus its consequence in one Shot, is rendered as nonsense or as nothing.
- **Shots do not meet.** Each first frame is drawn from the cast and place pictures alone, so the place, the light and the character's position in Shot 2 are a fresh guess.
- **Nothing looks at a finished Shot.** A frozen or broken Shot goes straight into the joined Film.

## What others do

Read on 2026-12-24.

- **Higgsfield's short-drama workflow** (its own instructions, read through its connector): reference pictures first (for each character a face and an outfit, then a sheet made from both; for each place an empty general view); every clip is made from those references and "never" from a start or end frame; "one readable event and at most two actions per shot", at most one key action per 1.5 s; every shot line "opens in motion and names what each body does"; a "frozen shot" is on its list of risky patterns; "never describe again what the picture shows: ... a second description is drawn as a second version"; one light sentence per scene copied word for word into every clip; a contact (a hit, grab, lift) gets "its own shot of 1.5 s or more ... with before, contact and after"; a mechanical check must pass before anything is sent, and every landed file is measured; no draft pass. It runs on a hosted model that makes a 44 s multi-shot clip in one go, which Backlot's local models cannot.
- **STAGE** (CVPR 2026, https://openaccess.thecvf.com/content/CVPR2026/papers/Zhang_STAGE_Storyboard-Anchored_Generation_for_Cinematic_Multi-shot_Narrative_CVPR_2026_paper.pdf): predicts a start and end frame pair for every shot, then gives the pairs to an off-the-shelf video model.
- **Last-frame seeding** (practitioner guides, for example https://lumalabs.ai/news/multi-scene-ai-video): the last frame of one clip, cleaned up by the image model, starts the next.
- **Wan 2.2 image-to-video guides** (vendor guides, for example https://www.veed.io/learn/wan-2-2-prompting-guide): prompt the motion only, one motion at a time; the picture already says what is there.

The Film session's own research (HANDOFF, "Films from one prompt") already covers the Sora 2 and Lightricks guides. Most web sources above are vendor blogs; the paper and Higgsfield's actual instructions carry more weight.

## Already in place

So that nothing here is proposed twice: one action and one camera move per Shot (`SHOTS_SYSTEM`), Shots of 2 to 5 s, a cast spec at rest with no pose or story object, a character keeps its kind, one look sentence for the Film and a light per part, first frames drawn from cast and place references, an optional exact last frame, motion-only video prompts, and the Storyboard pause. HANDOFF also lists as not built: several candidates per Shot with a vision check, and character sheets with more than one view.

## Solution

Nine tickets, cheapest first. 01 measures. 02 and 03 change only what the planner writes. 04 and 05 change how Shots are drawn and checked. 06 to 09 are larger or need a decision from the owner.

## Out of scope

Explicit content, sound design, interpolation, and anything that needs a hosted model.

## Triage

By the Film session, 2026-12-24. Nothing built. The evidence table matches what the real runs showed me frame by frame, and the diagnosis is sound: Preview is a real ceiling, and part of the trouble is written into the plan before any model runs.

Order to work in, with why:

1. **02 and the first checks of 09, together.** What the planner writes is the cheapest thing to change and is wrong in a way all four Films show. One real Film to confirm.
2. **05.** A frozen Shot should never reach the joined Film unmarked, and the measure exists.
3. **04, as option C first** (a carry-on Shot starts on the previous Shot's drawn last frame). It joins Shots without giving up the Storyboard review, which options A and B do. Needs about an hour of real runs and then the owner's choice.
4. **03**, once 01 and 04 have answered. It reverses a decision in ADR 0004, so the owner decides.
5. **06**: the label now, the Final pass after 01's Final and 720p clips.
6. **08**, after a ten-minute test of whether a sheet multiplies the character.
7. **07** stays with the reporter and the owner.

**01** runs alongside all of it and is the reporter's.

One thing the spec does not say and should: every Film so far was a fox and a lantern. Three of the faults (a body that cannot do the action, an upright animal, an object lit without contact) are about an animal handling an object, which is close to the hardest case there is. The DaSiWa check with a person doing one plain action per Shot looked right on a first try. Before concluding much about the pipeline, make one Film about people doing ordinary things on LTX-2.5.
