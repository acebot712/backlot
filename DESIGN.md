---
name: Backlot
description: A darkroom contact sheet you can make things on. A local image and video studio for one Creator on their own Mac.
colors:
  film-base: "#13100e"
  sheet: "#1b1714"
  raised: "#241f1b"
  hover: "#2e2722"
  rule: "#352d27"
  rule-strong: "#4a3f37"
  paper: "#f3ece2"
  paper-dim: "#c2b6a7"
  paper-faint: "#9b8e80"
  edge-amber: "#f0a43a"
  edge-amber-bright: "#f7b95c"
  amber-ink: "#1d1305"
  amber-soft: "rgba(240, 164, 58, .13)"
  amber-line: "rgba(240, 164, 58, .45)"
  grease: "#ea4b3c"
  grease-soft: "rgba(234, 75, 60, .14)"
  cream: "#f4e6d4"
  cream-soft: "rgba(244, 230, 212, .08)"
  cream-line: "rgba(244, 230, 212, .32)"
  ok: "#86c79c"
  bad: "#ef6a5c"
  bad-soft: "rgba(239, 106, 92, .12)"
typography:
  headline:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", system-ui, sans-serif"
    fontSize: "17px"
    fontWeight: 600
    lineHeight: 1.45
  title:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 650
    lineHeight: 1.45
    letterSpacing: "-.01em"
  prompt:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", system-ui, sans-serif"
    fontSize: "14.5px"
    fontWeight: 400
    lineHeight: 1.45
  body:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.45
  control:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.45
  label:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", system-ui, sans-serif"
    fontSize: "12.5px"
    fontWeight: 400
    lineHeight: 1.35
  caption:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", system-ui, sans-serif"
    fontSize: "11.5px"
    fontWeight: 400
    lineHeight: 1.3
  edge-print:
    fontFamily: "ui-monospace, \"SF Mono\", Menlo, monospace"
    fontSize: "11px"
    fontWeight: 600
    lineHeight: 1
    letterSpacing: ".06em"
    fontFeature: "\"tnum\""
rounded:
  stamp: "2px"
  frame: "3px"
  sm: "6px"
  chip: "8px"
  md: "10px"
  pill: "13px"
  lg: "14px"
  dock: "16px"
spacing:
  xs: "4px"
  sm: "6px"
  md: "8px"
  lg: "12px"
  xl: "14px"
  gutter: "22px"
components:
  button:
    backgroundColor: "{colors.raised}"
    textColor: "{colors.paper}"
    typography: "{typography.control}"
    rounded: "{rounded.sm}"
    padding: "0 12px"
    height: "32px"
  button-hover:
    backgroundColor: "{colors.hover}"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.paper-dim}"
  button-primary:
    backgroundColor: "{colors.edge-amber}"
    textColor: "{colors.amber-ink}"
    rounded: "{rounded.sm}"
    padding: "0 12px"
    height: "32px"
  button-primary-hover:
    backgroundColor: "{colors.edge-amber-bright}"
  button-on:
    backgroundColor: "{colors.cream-soft}"
    textColor: "{colors.cream}"
  create:
    backgroundColor: "{colors.edge-amber}"
    textColor: "{colors.amber-ink}"
    rounded: "{rounded.md}"
    padding: "0 16px"
    height: "36px"
  create-hover:
    backgroundColor: "{colors.edge-amber-bright}"
  field:
    backgroundColor: "{colors.film-base}"
    textColor: "{colors.paper}"
    typography: "{typography.control}"
    rounded: "{rounded.sm}"
    padding: "7px 10px"
  chip:
    backgroundColor: "transparent"
    textColor: "{colors.paper-dim}"
    typography: "{typography.label}"
    rounded: "{rounded.chip}"
    padding: "0 10px"
    height: "30px"
  chip-set:
    backgroundColor: "{colors.cream-soft}"
    textColor: "{colors.paper}"
  spark:
    backgroundColor: "transparent"
    textColor: "{colors.paper-dim}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "0 9px 0 7px"
    height: "26px"
  spark-dice:
    backgroundColor: "{colors.cream-soft}"
    textColor: "{colors.cream}"
  rebate:
    textColor: "{colors.edge-amber}"
    typography: "{typography.edge-print}"
    padding: "6px 2px 7px"
  new-stamp:
    backgroundColor: "{colors.edge-amber}"
    textColor: "{colors.film-base}"
    rounded: "{rounded.stamp}"
    padding: "2px 4px"
  dock:
    backgroundColor: "{colors.raised}"
    rounded: "{rounded.dock}"
    width: "min(940px, calc(100vw - 28px))"
  slip:
    backgroundColor: "transparent"
    textColor: "{colors.paper-faint}"
    typography: "{typography.label}"
    rounded: "{rounded.md}"
---

# Design System: Backlot

## Overview

**Creative North Star: "The Darkroom Contact Sheet"**

Backlot is a contact sheet on a light table in a darkroom. Every Generation is a numbered frame printed on warm film-base black, its frame number and kind burned into the rebate in amber edge print. The Creator scans the sheet, circles picks with a grease pencil, and sends the next idea from a composer docked at the foot of the sheet like a loupe and a notepad. The one job developing right now glows with safelight amber; everything else waits quietly in line.

It is an Operate surface, not a showroom. Density is moderate: a justified strip of frames that keeps each picture at its true aspect, compact 30 to 32px controls, and system type that never competes with the pictures. Character comes from the materials of film (edge print, rebate strips, safelight, grease pencil, dashed slips) rather than from decoration. The world refuses the grey SaaS dashboard: no cold greys, no purple gradient "AI" button, no settings-form first screen.

**Key Characteristics:**
- Warm film-base black ground; every neutral is warm and derived from it.
- Three reserved signal colors, each with one meaning: amber (edge print and action), cream (set and selected), grease red (marks).
- Frames sit flat on the sheet; only furniture that floats above it (dock, popovers, drawers, dialogs, toasts) casts shadow.
- System sans for all UI; platform mono only for edge print.
- Failures shrink to dashed slips so they never crowd out the work.

## Colors

A strict warm palette from film base to paper white, with three signal colors that each mean exactly one thing.

### Primary
- **Edge Amber** (edge-amber): the film-edge print color. Frame numbers in the rebate, the NEW stamp, primary actions (Create, primary buttons), the progress bar and border glow of the one developing job, the queue badge and fill, the text caret, and the focus ring. Hover brightens to **Edge Amber Bright**; text on amber is **Amber Ink**.

### Secondary
- **Cream** (cream, with cream-soft fill and cream-line border): selected and set states. A chip whose value has been changed from auto, a toggled button, the active option in a popover, the chosen camera move, the Surprise me spark, the drop target on the dock, and hover on dashed slots and sparks. Cream says "this is chosen", never "do this".

### Tertiary
- **Grease Pencil Red** (grease, with grease-soft): marks the Creator makes by hand. The hand-drawn like loop around a picked frame, the filled heart, the region brush stroke on the viewer canvas and its size slider.

### Neutral
- **Film Base** (film-base): page ground, field wells, slot wells.
- **Sheet** (sheet): frame and panel surfaces, drawers, sheets, dialogs.
- **Raised** (raised) and **Hover** (hover): default buttons, active segment in a segmented control, hover fills.
- **Rule** (rule) and **Rule Strong** (rule-strong): hairline borders and dividers; the strong rule for dashed slips, popovers and the dock edge.
- **Paper** (paper): primary text. **Paper Dim** (paper-dim): secondary text and idle controls. **Paper Faint** (paper-faint): hints, counts, placeholders, the kind tag in the rebate.
- **Ok** (ok) and **Bad** (bad, with bad-soft): engine status dot, failed slips, error toasts, danger hover. Functional only.

### Named Rules
**The Reserved Amber Rule.** Amber is the film edge and the go signal. It appears on frame numbers, the NEW stamp, primary actions, the one developing job and the focus ring, and nowhere else. If something is amber, it is either edge print or the next thing to press.

**The Cream Means Set Rule.** A control that has been changed from its default, or an option that is currently chosen, turns cream. Selection is never shown in amber.

**The Grease Is For Marks Rule.** Grease red belongs to the Creator's hand: likes and the region brush. It is never a button fill, a status, or an error.

**The Film Base Rule.** No stray greys. Every neutral is a warm step from film base toward paper; a new surface or border takes an existing step rather than a fresh grey.

## Typography

**Body Font:** the platform system sans (-apple-system, SF Pro Text, system-ui)
**Label/Mono Font:** the platform mono (ui-monospace, SF Mono, Menlo), for edge print only

**Character:** quiet, native and legible, so the pictures carry the expression. The single typographic flourish is the amber mono edge print under each frame.

### Hierarchy
- **Headline** (600, 17px): empty-state heading only.
- **Title** (650, 15px, -.01em): brand name, plan title, dialog title.
- **Prompt** (400, 14.5px, 1.45): the composer's main textarea, the largest text a Creator types.
- **Body** (400, 14px, 1.45): page default.
- **Control** (400, 13px): buttons, fields, popover options, segmented controls.
- **Label** (400 or 600, 12.5px): chips, sparks, tile overlays, stage lines, toasts.
- **Caption** (400, 11.5 to 12px): hints, field labels, panel section heads (600), popover group heads (600, paper-faint), secondary lines.
- **Edge Print** (600, 11px mono, .06em, tabular figures, uppercase kind words): the rebate under each frame and the frame number in the viewer header.

### Named Rules
**The Edge Print Rule.** Monospace is reserved for film-edge print: frame numbers and the kind tag in the rebate (and the raw error excerpt in a failed job). It never sets UI labels, buttons or headings.

**The Tabular Count Rule.** Every changing number (counts, timers, steps, frame numbers) uses tabular figures so values do not jitter while a job develops.

## Layout

The feed is a contact sheet: frames grouped under sticky day headings, laid in justified strips where each frame's flex weight comes from its aspect ratio (unit 190px, 130px under 820px), so a row fills the width while every picture keeps its true shape. Finished frames butt together into one dark strip with only a few pixels between them; the last strip keeps its natural height. Rows are separated by 22px. The feed is centered with a 1800px maximum and 18px by 22px padding, and its bottom padding tracks the measured dock height so nothing hides behind the composer.

The composer dock floats centered at the bottom (940px maximum, 16px from the edge). Its three rows are fixed in order: mode switch and hint; reference slots and prompt with idea sparks; the chip bar with Create at its right end.

The viewer is a two-column grid: stage and a 380px side panel (340px under 1100px); under 820px it stacks, stage at 52vh above the panel. Popovers, drawers (400px) and sheets (1040px by 680px maximum) layer above.

Spacing runs on small steps (4, 6, 8, 12, 14px) inside components, with 22px as the feed gutter. Breakpoints: 1100px (compress viewer, hide engine label) and 820px (icon-only top bar, single-column director fields, stacked viewer).

## Elevation & Depth

A hybrid. The sheet itself is flat: frames, panels and chips separate by tonal steps (film base, sheet, raised, hover) and warm hairline rules. Shadow is reserved for furniture that floats above the sheet.

### Shadow Vocabulary
- **Float** (`box-shadow: 0 18px 48px -12px rgba(0, 0, 0, .6), 0 2px 8px rgba(0, 0, 0, .35)`): dock, popovers, drawers, sheets, dialogs, toasts.
- **Lift on hover** (`box-shadow: 0 0 0 1px var(--line-2), 0 14px 30px -14px rgba(0, 0, 0, .8)`): a finished frame under the pointer.
- **Segment** (`box-shadow: 0 1px 0 rgba(255, 255, 255, .04) inset, 0 1px 3px rgba(0, 0, 0, .4)`): the active segment in the top bar view switch.
- **Safelight** (amber radial gradient pulsing 3.2s): the developing tile's glow; depth through light, not shadow.

Translucent floating bars (top bar, dock, tile action buttons, tags) use a warm tinted fill with backdrop blur so the sheet shows through.

### Named Rules
**The Flat Sheet Rule.** Nothing printed on the sheet casts a shadow at rest. Shadow means "this floats above the work".

## Shapes

Corners are gentle and tighten as things get closer to film. Frames themselves are nearly square-cornered (3px) and the NEW stamp is 2px, like a printed label; controls use 6px; chips 8px; cards, tiles and the Create button 10px; sheets and dialogs 14px; the dock 16px. Sparks and failed-job slips are pills (13 to 14px) with a dashed rule, the dash signalling "not yet a frame": a suggestion, or something that did not develop. Icons are 1.7px stroked line drawings at 14, 16 or 20px.

## Components

### Buttons
Compact and solid, warm rather than glossy.
- **Shape:** 6px corners (rounded.sm), 32px tall, 12px side padding; icon buttons are 32px square.
- **Default:** raised fill, rule border, paper text; hover steps to hover fill and the strong rule; presses down 1px.
- **Primary:** edge amber fill with amber ink text at 650 weight; hover brightens.
- **Ghost:** no fill or border, paper-dim text; hover gains the raised fill.
- **On:** cream text on cream-soft with a cream-line border (toggled state).
- **Danger:** neutral at rest; hover turns bad red with a bad-soft fill.
- **Create:** the composer's primary action. Edge amber, 36px tall, 10px corners, 650 weight, a faint inset top highlight, and the time estimate in a lighter small run.

### Chips
The composer's settings, each a plain word with an icon that opens a visual picker.
- **Style:** transparent, paper-dim, 30px tall, 8px corners; hover gains the raised fill.
- **Set:** once changed from auto, the chip turns cream-soft with a 1px inset cream-line ring and paper text.

### Idea Sparks
Dashed pills (26px, 13px corners) under the prompt that append a phrase. Hover fills cream-soft with a cream-line border and turns the plus icon cream. The leading Surprise me spark is solid cream. Sparks hide when the dock loses focus with text in the prompt.

### Cards / Containers
- **Corner Style:** 10px for tiles and plan cards, 14px for sheets and dialogs.
- **Background:** sheet on the film-base ground; library tiles sit on film base inside a sheet.
- **Shadow Strategy:** flat on the sheet (see Elevation & Depth).
- **Border:** 1px rule; the strong rule for plan cards and floating containers.
- **Internal Padding:** 12 to 14px.

### Inputs / Fields
- **Style:** film-base well, 1px rule, 6px corners, 13px text, 7px by 10px padding.
- **Hover / Focus:** hover takes the strong rule; focus turns the border edge amber. The composer prompt is borderless; the whole dock border carries its focus.

### Navigation
- **Top bar:** sticky, 56px (52px under 820px), translucent film base with blur, hairline bottom rule. Brand, a segmented view switch (All, Images, Videos, Liked; active segment raised), search, engine status dot, Queue with an amber count badge and an amber fill line along its bottom edge tracking the running job, Library, Quit.
- **Segmented controls** (views, composer modes): film-base or sheet track with a 3px inset; the active segment is raised with paper text, and in the composer its icon turns cream.

### Frame (signature)
A finished Generation on the contact sheet: the picture at its true aspect inside a 3px-cornered frame, a hover overlay that fades in the prompt and next-step actions (animate, vary, more) on translucent dark buttons, a like button top right, and below it the rebate in edge print: the two-digit frame number in amber, a solid amber NEW stamp until the Creator has opened it, and the kind (IMAGE, BEST, VIDEO, SHOT) in paper-faint at the right.

### Grease Loop (signature)
When a frame is liked, a hand-drawn open loop in grease red (3.2px round stroke, slightly overshooting its start) circles the frame. It draws itself once over 0.7s when just picked and is static afterwards.

### Developing Tile (signature)
The one running job: an amber-line border, an amber safelight glow that breathes over 3.2s, a pulsing amber dot with "Developing" and a plain-words stage, a 3px amber progress bar, and elapsed and remaining time in tabular figures. Queued jobs are compact, with a paper-faint dot and their place in line.

### Slip
A failed or cancelled job collapses to a dashed pill-height slip with its status, the prompt truncated in paper-faint, and icon actions to try again, change the idea, or dismiss. Failed slips take the bad color; cancelled slips stay paper-dim.

### Picker Proof
Every picker option shows proof of its effect: aspect shapes drawn to ratio, color swatches, one-line descriptions under style names, and camera moves as tiny animated scene diagrams that play on hover (the chosen move outlined in cream).

## Do's and Don'ts

### Do:
- **Do** keep amber for edge print, the NEW stamp, primary actions, the developing job and the focus ring.
- **Do** mark chosen and changed-from-default states in cream (cream-soft fill, cream-line border or ring).
- **Do** take every new neutral from the existing warm steps (film base, sheet, raised, hover, rule, rule strong).
- **Do** give every Generation a frame number in mono edge print and keep it marked NEW until seen.
- **Do** show proof in pickers: a swatch, a drawn shape, an animated diagram or a one-line effect.
- **Do** state time in plain minutes next to the action that spends it.
- **Do** respect reduced motion: the grease loop, safelight and camera diagrams collapse to their end state.

### Don't:
- **Don't** use amber for selection, decoration or secondary buttons.
- **Don't** use grease red for anything but the Creator's marks (likes and the region brush).
- **Don't** introduce cool or neutral greys, or a purple or gradient "AI" button.
- **Don't** set UI labels, buttons or headings in monospace.
- **Don't** put shadows on frames or panels that sit on the sheet.
- **Don't** let failures take frame space; they become slips.
- **Don't** write em or en dashes in any copy.
