Antti's daily chart-data refresh failed from mid-December 2026, as in the [December 21 failed run]. Artificial Analysis removed the release list from its models leaderboard page. Every model lost its family, lab and release date, so the parser stopped and kept the old data.

The parser now rebuilds that list from the public model catalog when the leaderboard page lacks it. Antti merged the [repair pull request] on December 21.

## Verification on 2026-12-21

The [manual refresh run] on master ran all 33 parser tests, saved 479 priced models and pushed data commit `3d7ef0d`.

[December 21 failed run]: https://github.com/akaihola/artificialanalysis-ai-parser/actions/runs/50607028475/job/156154565935
[repair pull request]: https://github.com/akaihola/artificialanalysis-ai-parser/pull/4
[manual refresh run]: https://github.com/akaihola/artificialanalysis-ai-parser/actions/runs/50742622580
