# Product

## Register

product

## Platform

web

## Users

People in Indian cities who have to decide something today: parents, schools, clinic staff, anyone who works or exercises outdoors. They are often in a hurry and on a phone, and need a straight answer more than a chart. A second audience reads the project itself: reviewers and interviewers who want to see how a figure was made and how it was tested.

## Product Purpose

VayuSense turns raw sensor readings into one answer a person can act on: how the air is now, how it is likely to be over the coming week, and what that means for the person asking. Each figure shows its date, how many stations stand behind it and, for a forecast, how far it has missed before. It covers 36 Indian cities. Success is a user leaving with a decision and knowing how sure they can be of it.

## Positioning

Many sites show an air quality index. VayuSense shows what the index rests on: the age and grade of each reading, the range and past error of each forecast, methods compared in the open including the ones that lost, and an AI chat whose figures are looked up in the data. It does not claim to be the only one or the most accurate. The GPU benchmark in the repository (48.39 times faster than pandas on one snapshot) is a separate experiment: the site does not use a GPU.

## Brand Personality

Clinical, trustworthy, calm. This is closer to a medical instrument than a consumer app: authority comes from precision and restraint, not urgency theatrics. Severity is communicated through clear data and honest numbers, never through aggressive color, blinking states, or alarmist copy. Calm does not mean soft: a severe reading should still land hard, but through the weight of the number itself, not through visual noise.

## Anti-references

Explicitly not a generic SaaS dashboard. No hero metric card cliche (big number, small label, gradient accent), no gradient text, no side stripe borders on cards, no cookie cutter admin template layout, no identical card grids repeated for every section. If a screenshot of this could be mistaken for a generic analytics SaaS product with the labels swapped, it has failed.

## Design Principles

Facts before advice, in the interface as much as in the agent architecture: every screen should let a person see the underlying numbers before it hands them an interpretation, mirroring the Data Analyst then Health Advisor pipeline.

Show the receipts. The trust grades, the published forecast errors and the checked chat answers are the project's proof points; the design should keep evidence (dates, station counts, method notes, citations to official documents) visible rather than hiding it behind a polished but unverifiable claim.

One straight answer over a wall of charts. The product's own pitch is "a straight answer, not a spreadsheet." Resist the pull toward becoming a conventional BI dashboard with charts for their own sake.

Clinical calm over alarmist noise. Severity is conveyed through honest data and typographic weight, not through red flashing UI or aggressive motion.

Serve both audiences without pandering to either. Every surface must be useful in a rushed daily moment and clear to someone seeing it for the first time.

## Accessibility & Inclusion

The target is WCAG AA: readable contrast at every colour the page can take, status never shown by hue alone, full keyboard use, names on every control, and a `prefers-reduced-motion` alternative for every animation. Contrast and control names are checked by script. The site has not been tested by people who use screen readers, so it should not be described as if it had.
