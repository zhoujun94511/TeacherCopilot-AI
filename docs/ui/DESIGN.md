# Design System: TeacherCopilot (智能教师工作台)

> Generated following Google Labs `taste-design` (`google-labs-code/stitch-skills@953d8f8`). Single semantic source of truth for Web, Android (Material 3 / Compose), and iOS (Apple HIG / SwiftUI).

## 1. Visual Theme & Atmosphere
- **Mood**: Editorial Classroom Studio — calm, tactile, uncluttered, built for daily classroom focus rather than enterprise admin fatigue.
- **Density**: `5.5 / 10` (Daily App Balanced) — breathable whitespace on dashboard and settings; crisp single-row high-density (`7.5 / 10`) on live classroom roll-call lists so teachers see 8+ students without excessive scrolling.
- **Variance**: `5 / 10` (Restrained Asymmetric) — one clear primary focal anchor per screen (e.g., today's active class card), supported by clean monochrome grouped lists rather than noisy multi-card grids.
- **Motion**: `6.5 / 10` (Fluid Spring Physics) — responsive spring transitions (`dampingRatio = 0.78`, `stiffness = 420` on Compose; `spring(response: 0.34, dampingFraction: 0.8)` on SwiftUI), tactile `0.97` press-scale feedback, smooth numeric transitions on attendance counters, and zero jarring instant jumps.

## 2. Color Palette & Roles
**Strict Calibration**: Neutral Zinc/Slate foundation + **maximum 1 calibrated primary accent** (saturation < 80%). Rainbow icon soup, neon blue-cyan gradients, and pure `#000000` black are **strictly banned**.

### Light Theme
- **Studio Canvas** (`#F6F7F9`) — Primary app canvas background
- **Pure Paper** (`#FFFFFF`) — Elevated grouped surfaces, navigation bars, bottom sheets
- **Subtle Fill** (`#ECEFF4`) — Input fields, inactive segmented pills, secondary containers
- **Charcoal Ink** (`#18181B`) — Primary headings, student names, key figures
- **Muted Steel** (`#64748B`) — Secondary metadata, timestamps, student numbers
- **Whisper Divider** (`#E4E7EC`) — `1px` hairline structural dividers (replacing heavy card borders)
- **Cobalt Ink (Single Accent)** (`#2558D9`) — Primary CTA buttons, active tab indicators, active class selection

### Dark Theme (Zero Pure Black)
- **Night Charcoal** (`#111318`) — Primary dark canvas background
- **Elevated Slate** (`#1A1E26`) — Grouped surfaces and bars
- **Muted Slate Fill** (`#242936`) — Input fields and inactive pills
- **Alabaster Ink** (`#F4F4F5`) — Primary text
- **Cool Ash** (`#94A3B8`) — Secondary text
- **Subtle Night Divider** (`#272D3B`) — `1px` hairline dividers
- **Soft Cobalt (Single Accent)** (`#5B8AF5`) — Primary interactive accent

### Functional Status Dots (Used ONLY for Attendance & Sync Semantics)
- **Present / Synced**: `#16A34A` (soft `#DCFCE7` / dark `#122D1E`)
- **Late / Pending**: `#D97706` (soft `#FEF3C7` / dark `#33250B`)
- **Absent / Error**: `#DC2626` (soft `#FEE2E2` / dark `#38171A`)
- **Leave / Info**: `#0284C7` (soft `#E0F2FE` / dark `#0D2C40`)

## 3. Typography Rules
- **Headlines**: Tight tracking (`-0.02em`), controlled scale (`20–24sp/pt`), hierarchy driven by weight (`SemiBold` / `Bold`) and ink contrast rather than oversized shouting text.
- **Body**: Relaxed leading, neutral secondary tone for descriptions.
- **Tabular Numerals**: Mandatory `tabular-nums` / `tnum` / `.monospacedDigit()` on all student numbers, attendance counts, and scores.
- **Banned**: Oversized Web subtitles inside mobile navigation bars; serif fonts in dashboards or operational screens.

## 4. Component Stylings
- **Buttons**: Flat calibrated Cobalt Ink (`#2558D9`), zero outer glow, tactile `0.97` spring press-scale.
- **Surfaces & Lists**: Prefer borderless white/slate grouped surfaces separated by `1px` Whisper Dividers (`#E4E7EC`) inset from leading icons, rather than boxing every item in heavy borders.
- **Quick Actions (Mobile)**: Monochrome dark-ink or subtle-tinted icon containers on neutral `#F1F3F7` squircles — **never** 8 competing rainbow neon colors.
- **Inputs**: Filled borderless rounded pill (`#ECEFF4`) with leading search icon and clear button; no clunky floating outlines on search bars.
- **Sync Status**: Compact subtle status pill (`● 已同步` / `● 离线`) in the top bar trailing slot — never a giant full-width alert banner glued across every tab.
- **Roll-Call Rows**: Single-row compact layout (`60dp/pt`) with subtle neutral monogram avatar, student name/number, and inline 1-tap `到 / 迟 / 假 / 缺` tactile pill selector so 8+ students remain visible on screen.

## 5. Layout Principles
- **Web**: Full-bleed fluid canvas with collapsible `236px ↔ 72px` sidebar, unified floating top-right toast stack, and responsive `sm / md / lg / xl` breakpoints.
- **Android**: Edge-to-Edge `WindowInsets`, Compact 5-tab `NavigationBar` (`<600dp`), `NavigationRail` (`>=600dp`), docked bottom action bar on roll-call and AI chat.
- **iOS**: Native `TabView` on iPhone (`.compact`), `NavigationSplitView` sidebar + detail on iPad (`.regular`), native `.searchable` and segmented controls.

## 6. Motion & Interaction
- **Tab Transitions**: Crossfade + subtle `12dp` slide with spring physics (`dampingRatio = 0.82`, `stiffness = 440`).
- **Tactile Press**: `0.97` spring scale on interactive cards, quick actions, and status toggles + light haptic feedback on iOS.
- **Numeric Feedback**: Animated integer transitions (`animateIntAsState` / `.contentTransition(.numericText())`) when attendance counts update.

## 7. Anti-Patterns (Strictly Banned)
- No Web-admin 2×2 KPI boxes on mobile home screens.
- No rainbow multi-color icon grids or neon blue-to-cyan gradient banners.
- No full-width warning banners duplicated on every mobile tab.
- No heavy card borders around every list row.
- No developer jargon (`SQLite`, `Outbox`, `SwiftData`, `Keychain`, `MinIO`, `Celery`, `API`) in teacher-facing copy.
- No pure `#000000` dark mode backgrounds.
