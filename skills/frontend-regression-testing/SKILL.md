---
name: frontend-regression-testing
description: Create, extend, and review durable browser regression tests for frontend changes, especially Playwright E2E, visual baselines, responsive layouts, and CI test coverage. Use for user-visible UI fixes, component or framework migrations, and browser test infrastructure; not for unrelated backend changes or one-off browser exploration.
---

# Frontend regression testing

Make user-visible frontend fixes reproducibly verifiable in the repository's normal test suite. Use the existing browser test framework; prefer Playwright where the project already uses or requests it. This workflow is framework-agnostic (Vue, React, or other). Project instructions determine exact baseline paths, supported browsers and viewports, CI commands, and review conventions.

## Discover and select coverage

- Inspect the project's instructions, package scripts, browser test configuration, test projects, fixtures, route inventory, approved screenshots and CI workflows. Identify the affected scenarios and existing tests before adding new files or dependencies.
- Derive a small checkable scenario matrix from the actual change: screen or component, user interaction, expected visible result, relevant viewport and role, and failure conditions. Include mobile or narrow layouts when the change can affect responsive behavior. Use lower-level tests for logic that does not require a browser.
- Reuse existing specs and fixtures that reach the affected screen. Extend assertions rather than duplicate entire flows. A temporary browser script or screenshot is useful for discovery, not a substitute for committed regression coverage.

## Author deterministic tests

- Exercise the actual application screen and interactions through the normal browser runner. For Playwright, use the project's existing `@playwright/test` fixtures and configuration. Prefer accessible roles and labels, then stable test IDs; avoid brittle selectors, arbitrary sleeps, and assertions tied to implementation details.
- Use isolated, synthetic, reproducible fixtures. Stabilize relevant clock, data, locale, fonts, browser and viewport through the project's established mechanisms. Never use real patient or customer data, production credentials, or a live destructive workflow. Mock only where the test's contract permits; do not mock away the behavior being verified.
- Demonstrate a regression test detects the defect on the original revision (or an equivalent controlled failing case) and passes with the fix. For a migration, compare expected behavior on the reference implementation with the new one. Explain if an equivalent failing comparison is unavailable.
- Commit new regression scenarios and their required synthetic fixtures with the change, using established test paths and normal CI discovery. Do not mark a test passing through retries, skips, weaker assertions, or broad screenshot tolerance.

## Visual changes and baseline preservation

- For rendering or responsive changes, compare the relevant approved baseline with the changed app under matching capture conditions. Test key interactions separately; a matching screenshot does not establish functionality.
- Use existing visual assertions and baseline storage/indexing. Never recreate known-good images on every run, overwrite approved reference images to make tests pass, or silently approve missing baselines. Use the project's explicit baseline update procedure only for intended, authorized visual changes.
- Where coverage is missing, capture comparable before and after images from the actual base and proposed versions. Commit the required approved baseline and any existing manifest/index entry according to repository policy. If the intended change requires a new or changed reference, preserve the old comparison evidence for review; distinguish actual, expected, and diff images. If a reference cannot be captured, report the gap rather than inventing it.
- Attach or link relevant before/after/diff evidence in the PR according to repository conventions. Have the independent reviewer inspect the comparison and verify that committed tests reproduce the scenario and detect the relevant regression when review is required. Do not expose private test data in artifacts.

## Run and report

- Run focused checks first, then the required normal suite or CI. Use the project's existing reproducible commands and count equivalent mandatory CI checks rather than duplicating expensive verification.
- For repeated scenarios, derive inventories, fixtures, selectors, baseline manifests, capture and comparison steps from machine-readable data or existing helpers. Encode new recurring rules into tested repository tooling when the expected savings justify it. Keep exception handling explicit; do not introduce a parallel test framework or large generic generator for a one-off change.
- Report affected screen/interaction/viewport coverage, exact commands and results, baseline changes and evidence, and remaining gaps or flaky tests. Distinguish local checks from CI and reviewer evidence. Keep changes scoped to the requested frontend work.

For API details, consult the installed Playwright version or official documentation: [best practices](https://playwright.dev/docs/best-practices), [visual comparisons](https://playwright.dev/docs/test-snapshots), and [CI](https://playwright.dev/docs/ci). Use available specialized skills for detailed test syntax when they fit; do not require installing a separate skill or MCP server.
