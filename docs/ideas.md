# Ideas and backlog

## Input lockout protection

- Before a change that could leave no usable keyboard and pointer, start a service-side confirmation countdown (initial default: 10 seconds).
- Show the remaining time in the UI and require explicit confirmation to keep the new configuration.
- Automatically restore input if the countdown expires, the client disconnects, or confirmation cannot be received.
- Account for composite peripherals, other usable input devices, hotplug, and imperfect device classification. A confirmed countdown does not prove every device is usable.
- Consider accessible confirmation and configurable timing. Keep the emergency keyboard shortcut available independently.

Deferred until after the current Linux control milestone.

## Input event refinements

- Consider monitoring keyboard input throughout an authorised session rather than only while devices are muted.
- Standardise shared keyboard key identifiers and their representation across platform adapters.

Deferred until after the current functionality and cleanliness pass.

- Defer emergency keyboard shortcuts and generic input capture to `experimental/input-events` (preserved at `90f99ca`). For the first milestone, replace the shortcut with a service-side countdown when all listed devices are muted.
