# ARCOVA Video Enhancement Handoff

## Fast MVP plan for subject-aware, animated 2D explainers

**Updated:** 25 December 2026  
**Repository:** `E:\IDE\ARCOVA`  
**Purpose:** Practical planning handoff. This document describes proposed work; it does not claim the enhancement is implemented.

## 1. Goal

Make each concept feel like a short visual explanation that changes as the
narration progresses. Use multiple layouts, diagrams, object movement, and
transitions. Do not leave a single card on screen and merely reveal more text.

The reference is the supplied PCA infographic: show the data, highlight a
direction, transform the view, and reveal the result. The target is clean,
engaging 2D teaching visuals—not cinematic footage or photorealistic video.

The user's later reference images add **subject-specific art direction**:
space illustrations for astronomy, labeled scientific diagrams for biology,
period-aware scenes for history, technical environments and system diagrams
for computing, precise schematics for physics, and illustrated maps/flows for
economics. Treat these as style examples, not assets to copy. A module should
select a coherent style that fits its subject; style must not override factual
accuracy or legibility.

## 2. What is wrong today

`backend/app/services/visual_engine.py` uses Pillow to draw a card layout and
FFmpeg to encode progressive frames. It reveals elements and a progress bar,
but the composition mostly stays the same. The scene currently has one
`VisualSpecification`, not a storyboard of several visual beats and timed
actions.

Also, the last full-module run used the deterministic Lesson Director
fallback. It generated fallback visual specifications from narration. The
existing Groq-backed AI planning path did not complete successfully for that
run. Improve the storyboard contract and renderer first, and keep AI planning
success as a separate measured gate.

## 3. MVP decision

### Build a trusted vector animation path first

Upgrade the existing visual service to render a validated, time-based 2D
storyboard with SVG/vector-style elements and FFmpeg output. Keep the current
Python service boundary and reuse the existing media paths, cache, assembly,
and player integration.

This is the best first MVP because it:

- Gives ARCOVA exact readable labels, equations, data, arrows, and diagrams.
- Can show real state changes and transformations rather than text reveal.
- Does not require downloading a large model, new model credentials, or paid
  video calls.
- Can be tested with fixed storyboards even while the live AI Director path
  is being stabilized.
- Can serve different subjects through a small set of visual compositions.

This is not a commitment to keep Pillow forever. If the current drawing
backend cannot deliver sharp vectors and smooth motion within the prototype
budget, benchmark SVG/Canvas-to-FFmpeg against the existing renderer. Keep
Remotion as a later alternative if the React-based renderer is worth its
licensing and deployment requirements. Do not build three renderer backends
for the MVP.

### Orchestration: two roles, same model/key first

Separate the responsibilities into two **roles** so the visual work has its
own focused instructions and output schema:

1. **AI Lesson Director:** understands the uploaded source, selects concepts
   and teaching order, writes grounded narration, and carries page/slide refs.
2. **Visual Director:** receives the validated lesson plan and decides the
   module's subject-fit style, beat layouts, and typed animation actions.

These roles can call the **same configured LLM through the existing provider
and API key**. “Two roles” does not mean two model vendors or two API keys.
Use a second model/provider only if a benchmark later shows a concrete quality
gain that justifies its key, quota, cost, and operations.

The Visual Director returns a validated storyboard, not rendered video or
executable animation code. The trusted renderer turns that storyboard into
motion graphics. This separation may make visual planning clearer, but the
extra model call can add latency; benchmark it against one combined call. To
keep MVP latency bounded, call the Visual Director once per lesson or bounded
lesson group—not once per visual beat—and use deterministic code for schema
checks, layout, rendering, and QA.

LangGraph can coordinate model-driven and deterministic nodes, retain shared
workflow state, and checkpoint long-running work. It does not itself improve
visual quality or make inference faster. ARCOVA already has generation-job
states, retries, and pipeline orchestration, so adding LangGraph on top may
duplicate those controls. Do not add it just to route one prompt through
multiple named nodes.

Use LangGraph only if a focused prototype shows that checkpoints/resume or
clear per-step state materially help the long-running generation job. If
adopted, keep the graph small:

```text
existing extraction
       -> Lesson Director LLM call + deterministic source validation
       -> Visual Director LLM call + deterministic storyboard validation
       -> (optional one bounded repair) or truthful fallback
       -> audio and visual render tasks
       -> existing FFmpeg assembly and QA
       -> existing Developer review state
```

Keep renderer work in trusted code. The models return validated declarative
lesson/storyboard data, never code. Keep style and beat planning together in
the Visual Director call instead of calling the LLM separately for subject,
style, each beat, transitions, and animation instructions. [LangGraph
overview](https://langchain-ai.github.io/langgraph/)

### Keep Manim optional

Manim is useful for precise math, geometry, and graph demonstrations, but it
is not a universal subject renderer. Use it only if the PCA prototype shows a
clear quality advantage that is worth another rendering path. Manim provides
vector objects and timed transformations, which suit mathematical animation.
[Manim docs](https://docs.manim.community/en/stable/tutorials/building_blocks.html)

### Defer LTX, Wan, and Hugging Face inference

LTX-2.5 and Wan 2.2 make generated video clips; they are not the quickest way
to get accurate changing charts, equations, arrows, or small labels. They can
be evaluated later for illustrative backgrounds or short visual inserts, with
ARCOVA drawing technical information on top. They do not replace the
storyboard or trusted renderer.

Wan 2.2's official 5B instructions call for a GPU with at least 24 GB VRAM;
this repository's recorded PC has a 4 GB GTX 1050 Ti. Local Wan generation is
therefore not a practical MVP path. LTX-2.5's open-source workflow includes a
22B distilled transformer and generation time depends on GPU/VRAM, so do not
assume it will run quickly on the local PC. Hosted inference adds provider
setup, cost, and waiting time. [LTX quick start](https://docs.ltx.io/open-source-model/getting-started/quick-start),
[Wan 2.2 model card](https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B)

No Hugging Face token or video-generation API key is needed for the vector
MVP. LangGraph also does not require a new model API key; it uses the
configured model client. Consider one image model only after vector visuals work and a specific
concept benefits from an illustration. Never rely on generated pixels for
exact labels, equations, numeric plots, or diagram connections.

## 4. MVP storyboard shape

Add a versioned, bounded visual timeline to a scene while preserving current
scene IDs, narration, source refs, voice fields, and media keys. Each beat
describes a teaching view, its elements, timed actions, and the narration span
it supports.

Proposed shape, for planning only:

```json
{
  "visual_plan_version": "1",
  "style_id": "clean_scientific_2d",
  "beats": [
    {
      "beat_id": "scene_001_beat_01",
      "sequence_index": 1,
      "narration_span": "The data points cluster along one direction.",
      "source_refs": ["page:4"],
      "composition": "scatter_plot",
      "elements": [
        {"id": "points", "kind": "point_cloud", "label": "Data"},
        {"id": "axis_1", "kind": "axis", "label": "Main direction"}
      ],
      "actions": [
        {"target": "points", "type": "appear", "duration_ms": 600},
        {"target": "axis_1", "type": "draw_path", "duration_ms": 900}
      ],
      "transition_out": "transform"
    }
  ]
}
```

The schema must use allowlisted composition, element, action, and transition
types with strict limits. Do not accept arbitrary HTML, SVG text, Python,
JavaScript, shell, or renderer code from the LLM. Trusted application code
interprets the schema.

## 5. First visual library

Build only the compositions needed for two representative lessons:

| Composition | Teaching use | Example actions |
|---|---|---|
| Scatter plot / graph | PCA and data concepts | Plot points, draw axes, highlight vector, project points, update labels |
| Process flow | Hadoop or another system pipeline | Move data between stages, reveal a node, light the active path |
| Compare / before-after | Contrasts and transformations | Split view, transform one object, highlight the difference |
| Timeline | Ordered events | Add events in sequence, pan to the next period |
| Labeled structure | Components of a system or organism | Reveal parts, draw connections, focus on one component |

For the MVP, support a small action set: appear, move, draw path, highlight,
transform, focus/zoom, and transition. Add more only when a benchmark lesson
needs it.

Apply the shared reference gallery selectively:

- **Astronomy:** illustrated space environments and orbital/scale diagrams.
- **Biology:** clean labeled anatomy/cell views; render all labels and leader
  lines as trusted vector elements.
- **History:** period-inspired illustration plus a timeline/map where the
  source supports it; do not invent historical details for atmosphere.
- **Computer science:** system/network/data-flow diagrams, with an optional
  server-room illustration as supporting art.
- **Physics:** exact vector fields, forces, particles, experiments, and
  transformations.
- **Economics:** map/supply-chain/resource-flow illustrations and clear
  cause/effect diagrams.

These are art-direction presets, not six separate rendering engines. Keep one
small animation runtime and choose compositions/styles from validated data.

## 6. Two-concept prototype

Use a fixed, human-reviewed storyboard first. This separates renderer quality
from AI provider reliability.

### PCA

1. Data cloud appears on axes.
2. Main direction draws through the cloud.
3. A second direction appears; the main direction is emphasized.
4. Points move onto the new axes.
5. The simplified result remains visible for the takeaway.

### One non-math concept

Use a Hadoop data pipeline from the uploaded module, or a biology process.
Show components and data/state moving between them. The two prototypes must
look and behave differently; do not solve both by swapping text in one card.

## 7. Build sequence

1. **Baseline:** capture current output and record render time for the two
   concepts.
2. **Contract:** define the beat/timeline model, bounds, source refs, and
   narration spans. Preserve legacy specs as a fallback.
3. **Renderer prototype:** implement the small vector/action library and
   actual layout changes/transforms. Keep output at the existing 1280x720
   target unless tests justify changing it.
4. **Timeline sync:** map beats to narration and word timings from Stage 5A.
   Keep narration as the assembly duration authority.
5. **Pipeline:** connect the visual timeline through the existing
   `render_scene_visual` boundary; include visual-plan and renderer versions
   in cache identity.
6. **Developer review:** expose a beat preview, renderer errors, fallback
   status, and per-stage progress before rendering an entire module.
7. **Cross-subject acceptance:** verify both prototypes and one complete
   generated module before enabling the new path by default.

Do not first build an image/video-provider abstraction, a new hosted service,
or a large generic authoring platform. Add that complexity only when a
passing prototype proves it necessary.

## 8. MVP quality and speed checks

Acceptance criteria:

- At least three meaningful beats for a multi-step concept.
- At least two visible object movements/transforms, not counting text reveal
  or a progress bar.
- Each beat changes composition, object state, or camera focus.
- Labels and numeric values are rendered as readable text and match structured
  source data.
- Beat timing follows narration and subtitles.
- PCA and a non-math example both render; they have distinct visual
  compositions.
- Empty/invalid storyboards fail clearly; legacy fallback is recorded
  honestly.
- Cached repeat renders reuse output; changed storyboard/style/renderer
  version invalidates it.
- Measure storyboard time, render time, assembly time, cache hits, and total
  time separately. Compare those numbers with the static-card baseline.
- Final video plays through the existing player with synchronized audio and
  subtitles.

Keep motion purposeful and readable. Avoid constant movement, excessive
effects, crowded layouts, and rapid transitions that outrun the narration.

## 9. Hugging Face / generated media decision gate

Only test a hosted or local image/video model if a reviewed vector prototype
fails a specific visual need. Record:

- The concept and exact visual gap it solves.
- Model card/license and permitted use.
- Hardware or hosted endpoint requirements.
- One-clip latency, per-lesson time, and estimated cost.
- Style consistency and source adherence.
- How ARCOVA overlays verified labels and diagrams.

Keep generated media optional and cached. Do not generate one model clip per
sentence as a default pipeline; it will likely increase latency and cost
without guaranteeing better teaching.

## 10. Current code touchpoints

| Area | Existing file(s) | Planned work |
|---|---|---|
| Visual spec and lesson schema | `backend/app/services/lesson_plan_schema.py` | Add versioned beat/action models. |
| Lesson and visual planning | `backend/app/services/lesson_director.py`; `lesson_director_metadata.py` | Produce structured visual beats when AI planning is healthy; preserve deterministic fallback. |
| Visual renderer | `backend/app/services/visual_engine.py` | Render timelines, multiple compositions, object motion, and transitions. |
| Generation and persistence | `backend/app/services/generation_pipeline.py` | Persist storyboard metadata and truthful fallback/progress telemetry. |
| Assembly | `backend/app/services/assembly.py` | Preserve audio-authority synchronization and verify output. |
| Developer UI/API | `backend/app/routers/developer.py`; `apps/developer-web/src/App.tsx` | Preview storyboards and show progress/errors. |
| Student playback | `backend/app/routers/student.py`; `apps/student-web` | Verify published clips, audio, and subtitles play together. |
| Tests | `backend/tests/test_stage5_visual_engine.py`; `test_lesson_director_provider.py` | Cover schema, transitions, source refs, timing, cache, and two concepts. |

## 11. Current limitations and gates

- The current 2D renderer is not yet the proposed multi-beat animation
  system.
- The most recent Module 2 job used the deterministic planner fallback;
  successful live AI Lesson Director planning must be verified separately.
- The full local 58-scene pipeline previously took about 13 minutes 46 seconds
  of build time, excluding queue wait. Any added model calls must justify
  their extra latency.
- The generated Module 2 draft reached `awaiting_review`; publishing and
  Student Portal playback of that course were not verified in the recorded
  run.
- Do not claim universal accuracy from one PDF. Flag unreadable or unsupported
  source material instead of inventing content.

**Recommended MVP:** a validated Lesson Director plan followed by a Visual
Director storyboard call, initially using the same configured model/key, plus
a small trusted vector animation library. Test on PCA and one non-math
concept. Keep Manim as a possible math specialist. Defer LTX/Wan and Hugging
Face inference until the MVP demonstrates a concrete need. This separates
content accuracy from visual direction without adding another provider key or
a large local video model; the second planning call must still be measured for
latency.
