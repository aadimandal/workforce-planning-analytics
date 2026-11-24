# Rendered product evidence

The left column shows the accepted V1 build on first load. The right column shows the product build at the same viewport size. Capture used local FastAPI, the built React interface, Chromium 159.0.8154.6, and synthetic data.

| Viewport | V1 baseline | Workforce AI |
| --- | --- | --- |
| Desktop · 1440 × 960 | [Before](screenshots/before-desktop.png) | [After](screenshots/after-desktop.png) |
| Mobile · 390 × 844 | [Before](screenshots/before-mobile.png) | [After](screenshots/after-mobile.png) |
| Tablet, dark · 820 × 1080 | | [Dark appearance and workspace layout](screenshots/after-tablet-dark.png) |
| Mobile navigation | | [Expanded workspace sidebar](screenshots/after-mobile-navigation.png) |
| Assistant result | | [Completed forecast, staffing and workbook steps](screenshots/after-conversation.png) |
| Plan restored through its ID | | [Supporting analytical artifact](screenshots/after-artifact.png) |
| Business onboarding | | [Proposed requirements and clarifications](screenshots/after-business-review.png) |
| Spreadsheet validation | | [Selected worksheet and column quality](screenshots/after-file-profile.png) |

The captured conversation ran against the bundled synthetic two-site training history. Chromium checked the compound operation's verified facts and step receipts, fetched its authorized 26,579-byte XLSX, and opened the supporting result. The capture asserted the viewport width, visible composer bounds and clean page-error log. The mobile navigation check opened the drawer and closed it with Escape. Visual review caught a shifted card and an unwanted zero beneath the assistant reply. The final capture includes both fixes.

The final browser regression suite covers native keyboard navigation, reduced-motion import progress, analytical charts and scoped artifacts, spreadsheet preparation after reload, workspace switching and conversation recovery. Screen readers, Safari, Windows, color-contrast certification and a measured manager usability study remain unverified.
