# RTK - Rust Token Killer

**Usage**: Token-optimized CLI proxy (cuts up to 90% of bash output)

## Meta Commands (always use rtk directly)

```bash
rtk gain              # Show token savings analytics
rtk gain --history    # Show command usage history with savings
rtk discover          # Analyze Claude Code history for missed opportunities
rtk bypass <cmd>      # Execute raw command without filtering (for debugging)
```

## Hook-Based Usage

The Claude Code hook automatically rewrites the commands rtk supports (such as `git status`, `ls`, `grep`). Others, such as `git rev-parse` or `head` after a pipe, run unchanged.
Example: `git status` → `rtk git status` (transparent, 0 tokens overhead)
