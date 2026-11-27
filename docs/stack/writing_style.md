# Writing style for guides, manuals and books

The model is the technical book publishers' house style (O'Reilly, Manning, Packt, No Starch): explanatory,
formal, complete, and testable. Adopted November 2026 after a reader found earlier guides "poetic" and vague.

## Voice
- Declarative, third person or imperative. "The project stores paths, not data." / "Open Layer Properties."
- No metaphor, no rhetorical questions, no slogans, no dramatic short sentences ("Nothing is lost."), no em-dash
  asides. Never "simply", "just", "easily", "magic", "powerful", "seamless".
- Every claim is either a definition, a procedure, a measured result (with the number and its source), or a stated
  limitation. Opinions are labelled as recommendations and give the reason.
- Define each term before or where it is first used, in one sentence, then use it consistently (one name per thing:
  "layer", not "layer/dataset/file" in turn). Spell out abbreviations once: Coordinate Reference System (CRS).

## Structure of a chapter
1. **Goal** box: what the reader will be able to do, in one or two sentences.
2. **Prerequisites**: software, accounts, files, and earlier chapters needed.
3. **Concepts**: the minimum theory needed to understand the steps, with definitions.
4. **Procedure**: numbered steps. One action per step. Menu paths in the form `Layer > Add Layer > Add Raster
   Layer`; exact field names and values; the expected result of the step ("The layer appears in the Layers panel
   as ..."). A screenshot after each step whose result is visual; its caption names the numbered markers.
5. **Check** box: how to verify the result, with the value to expect.
6. **Explanation**: why the steps work, which parameters matter and how to choose them.
7. **Limitations and troubleshooting**: known failure modes with the error text and the fix.
8. **Summary checklist** and, where useful, **Exercises** with answers or expected outputs.

## Steps
- Imperative, present tense: "Click **Run**." Not "You will now want to click Run."
- Include every step from a clean computer: installation, account registration (with placeholders), where files
  are saved, how they are named. Do not assume data or settings from earlier sessions.
- Give real values used in the book (dates, coordinates, scene identifiers) so the reader can reproduce the figure,
  and say which values the reader should change for their own area.
- When a step needs an account, state the registration steps, that a verification e-mail follows, and which page
  to open after verification. Screenshots of forms use placeholder data only.

## Figures and tables
- Whole application windows (house style; see urdu_and_tutorials.md). Numbered markers; the caption explains each
  number. Personal data (account names, e-mail addresses) are blurred.
- Every figure is referenced in the text before it appears and its caption stands alone.
- Tables have units in the header and a source line.

## Numbers
- Report measured values with units and sensible precision (3,761 km^2, not 3761.2847). Say how the number was
  obtained (tool, input layer, date). Round consistently within a table.
