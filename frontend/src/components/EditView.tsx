import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

interface Props {
  initial: string;
  onSave: (text: string) => Promise<void> | void;
  onCancel: () => void;
}

export function EditView({ initial, onSave, onCancel }: Props) {
  const [value, setValue] = useState(initial);
  const ref = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    ref.current?.focus();
  }, []);

  return (
    <div className="space-y-3">
      <Textarea
        ref={ref}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        className="min-h-[400px] w-full p-4 font-mono text-[13px] leading-[1.6] bg-bg-elevated-2 border-border-strong resize-y"
      />
      <div className="flex gap-2">
        <Button
          onClick={() => onSave(value)}
          className="bg-fg-brightest text-[#0a0a0a] hover:bg-fg-muted font-semibold"
        >
          Save
        </Button>
        <Button
          variant="outline"
          onClick={onCancel}
          className="bg-bg-elevated-2 border-border-hairline text-fg"
        >
          Cancel
        </Button>
      </div>
    </div>
  );
}
