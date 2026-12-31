# Working on Preset Extras

Start with [README.md](README.md) for the user workflow and [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for the code and test boundaries. These instructions apply throughout this repository.

- Keep work inside an isolated checkout. Never discover, start, stop or modify a user's WebUI, model library, credentials, generation history or real presets to run tests.
- Reproduce a defect or specify a feature in a failing test first. Implement the smallest change that passes, then refactor and run the full suite. Separate independent features and regression fixes into reviewable commits.
- Treat the pinned reForge and ADetailer source as the integration contract. Check the actual host when event signatures or component layouts change. Keep all runtime changes inside the extension and remove only hooks it owns.
- Keep drafts per session. Do not silently overwrite an unavailable integration, move data between generation tabs, store script indices, or pass arbitrary saved dictionaries through to Gradio. Never log prompts.
- Require independent design and implementation-plan reviews for major changes. Have multiple reviewers cover every code change, including tests and CI. Use four reviewers with complementary expertise and a separate consolidator for major changes. Validate findings against the source, add regressions, resolve blockers and obtain explicit passes before promotion.
- Run the pinned contract tests and hosted live test before promoting integration changes. Compare the tested tree with the proposed main tree and record any untested paths. Update user and developer documentation when behavior changes.
- Use a feature branch, a clean worktree and a fast-forward or reviewed merge. Do not force-push shared history or publish credentials, user data, captured presets or model files.
