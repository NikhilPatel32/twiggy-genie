import { Leaf } from "lucide-react";

export default function Brand() {
  return (
    <div className="flex items-center gap-3">

      <div
        className="grid h-11 w-11 place-items-center
                   rounded-2xl bg-accent text-primary"
      >
        <Leaf size={24} strokeWidth={2.8} />
      </div>

      <span
        className="text-2xl font-extrabold
                   tracking-[-0.06em]"
      >
        twiggy<span className="text-orange-500">.</span>
      </span>

    </div>
  );
}