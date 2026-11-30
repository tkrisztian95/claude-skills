## Visual checks with Playwright MCP

After implementing a feature, use the Playwright MCP tools for a quick visual
sanity check without leaving Claude Code:

```
mcp__playwright__browser_navigate   →  http://localhost:3000
mcp__playwright__browser_take_screenshot
mcp__playwright__browser_click / browser_fill_form   # exercise the feature
```

Typical flow: navigate → screenshot → interact → screenshot again. Use
`browser_snapshot` for an accessibility-tree view when you need element structure
rather than visuals. Useful for verifying modal states (loading / preview /
error) and multi-step flows without manually opening a browser.
