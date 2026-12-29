# Plan: spec 135

`care-summary.ts` computes the rows; `CareDaySummary.tsx` draws them as inline SVG with classes only, because the page's security
policy refuses inline styles. Built on spec 134. Rollback: revert the commit.
