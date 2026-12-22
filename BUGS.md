# Whisker issues

## Settings emits a React ref warning in development

Open Settings from the title bar after running `npm run dev` in `frontend`. In both Chromium and WebKit, React 18 warns that `Primitive.div.SlotClone` passes a ref to the `DialogOverlay` function component in `frontend/src/components/ui/dialog.tsx`. The dialog opens and closes, and the production build did not emit the warning.

Reproduced on 0.21.1 (f823ded) and the 0.21.2 dependency update. Check forwarding the ref to `DialogPrimitive.Overlay` and verify opening, Escape, outside clicks and focus restoration.
