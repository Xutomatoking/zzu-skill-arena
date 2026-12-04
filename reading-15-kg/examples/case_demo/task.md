# Demo case (development fixture only)

Two independent open-access papers on LiFePO4 cathodes are supplied as a
paragraph index (`material.json`), per-paper views (`primary-material.json`,
`secondary-material.json`) and a corpus manifest with DOI, authors, hash and
licence. The loader also accepts JATS XML directly; this bundle ships the JSON
view so the example stays inside the text-file types the platform accepts.

Build one graph that keeps both papers' nodes, relations and sources. Record the
basis for every cross-paper merge and every deliberate non-merge. Run at least
three real queries and return their results with paragraph-level evidence.

Notes that hold for the real evaluation too:

- Paragraph ids are the organizer's JATS ids; there are no PDF page numbers.
- Root DOI/title/authors describe the FIRST paper only.
- A shared method or material term does not imply a shared sample, dataset or
  test condition.
- Unreported values and in-source conflicts must stay visible, not be filled in.
