# Architecture Context Read Size Findings

## Summary

The historical job audit found no blanket 100-line limit on architecture
context. Claude Code's `Read` tool defaults to the first 2,000 lines, but the
agent can supply an explicit `limit`. Several past jobs did exactly that,
including limits of 80, 100, and 200 lines.

The important distinction is:

- **Filesystem access** means a process opened, listed, or stat'ed a file. This
  may include bootstrap, indexing, repository traversal, and generated assets.
- **API context** means file content was returned by a tool and included in a
  subsequent Claude API request. This is the content the model could actually
  use.

A file appearing in `strace` does not prove that its complete contents reached
  the model. The API request dumps are needed to determine that.

## Audit scope

The audit covered the logged jobs under the feature workspaces:

- `workspace/ci/feature-1`: 25 paired strace/API-dump runs
- `workspace/ci/jira-rhairfe-1`: 2 paired runs
- `workspace/local/feature-1`: 18 paired runs
- `workspace/local/jira-rhairfe-1`: 5 paired runs

The primary results came from the corresponding `logs/strace`,
`logs/apidumps`, and JSONL files.

## Observed explicit read limits

Examples found in the API request dumps include:

```text
odh-dashboard.md           limit: 100
rhods-operator.md          limit: 100
component-map.json         limit: 100
mcp-lifecycle-operator.md  limit: 100 in a review run
workbenches-operator.md    limit: 80
model-registry.md          limit: 80
notebooks.md               limit: 80
```

Some later runs used limits of 200 for selected files, but this was still an
explicit partial read rather than an automatic default.

The initial strategy refinement therefore had a context set resembling:

```text
PLATFORM.md
odh-dashboard.md           first 100 lines
rhods-operator.md          first 100 lines
mcp-lifecycle-operator.md  full read in that run
rhoai-mcp.md               full read in that run
workbenches-operator.md    first 80 lines
model-registry.md          first 80 lines
notebooks.md               first 80 lines
selected active overlays
```

## Overlay findings

The audit did not find evidence of a blanket first-100-lines rule for
overlays. The overlays that were actually read were transferred through the
API through their final lines:

| Overlay | Source lines | Highest observed transferred line |
| --- | ---: | ---: |
| `0008-no-external-operator-auto-install-policy.md` | 33 | 33 |
| `0015-openshell-agent-sandbox.md` | 79 | 79 |
| `overlays/README.md` | 85 | 85 |

Large overlays such as the KServe/llm-d and model-runtime overlays were opened
or enumerated during one Epic bootstrap run, but their contents were not
observed in that run's API request context.

## The anomalous Epic bootstrap run

One early Epic decomposition run touched 202 architecture-context files. It
walked historical architecture versions from RHOAI 2.10 through 3.6, diagrams,
component maps, overlays, and repository metadata.

This represents broad bootstrap/indexing/filesystem traversal, not 202 files
sent to Claude. The API dumps show a much narrower set of component documents
being explicitly read for model context.

When interpreting strace, exclude or separately classify:

- directory opens and `O_DIRECTORY` operations
- `O_PATH` and metadata-only operations
- `.git`, `.analyzer`, and `.generation` paths
- directory listings and bootstrap scans
- nested syscall text captured inside a traced `read()` payload

Also note that `strace -s 1000` truncates individual traced strings. It is
useful for proving access and ordering, but it is not a reliable reconstruction
of complete file contents. API request dumps are the better source for
measuring model-visible content.

## What component documents should contain

Component documents do not need to be artificially constrained to 100 lines.
Longer documents are reasonable when they contain useful detail. However, the
opening section should be designed as the likely first context window and
should provide a complete high-value summary:

1. Component purpose and user-facing responsibility
2. Owning team and repository
3. Deployment model and major runtime objects
4. Public APIs, CRDs, protocols, and integration points
5. Dependencies and important dependency constraints
6. Key architecture decisions and non-obvious limitations
7. Links or headings for deeper implementation detail

This makes a partial read useful without pretending that a partial read is a
complete review.

## Recommended skill behavior

Skills should not rely on an arbitrary first-100-lines convention. They should:

- read the summary and metadata first;
- identify relevant components from the strategy or task;
- read the relevant component documents by section or targeted line ranges;
- paginate through longer documents when the requested section extends beyond
  the initial range;
- explicitly record which files and ranges were used;
- treat a `limit` as a partial read, not as proof that the document is fully
  understood;
- preserve active overlays as high-priority corrections and read the relevant
  `Fact` and `Impact on Strategies` sections in full.

For reviews, the skill should fail or warn when an architecture claim depends
on content outside the ranges it read. For refinement, the skill should either
read the relevant sections or state that the architecture evidence is
incomplete.

## Practical recommendation

Keep component documents well structured rather than enforcing a hard size
limit. Put the architecture summary in the first section, use stable headings
for detailed material, and update the skills to request targeted ranges or
continue reading when more evidence is needed.

The observed problem is therefore primarily a **retrieval/read-strategy
problem**, not simply a documentation-length problem.
