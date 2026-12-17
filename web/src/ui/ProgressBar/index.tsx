// A progress bar: the part done (0…1) as a filled track, or null — running, the end not known (a
// stripe runs along). label names it for screen readers (role progressbar, the percent as value).

import { cx } from "@/shared/cx";
import css from "./ProgressBar.module.scss";

interface Props {
  value: number | null;
  label: string;
  className?: string;
}

export function ProgressBar({ value, label, className }: Props) {
  const part = value === null ? null : Math.min(1, Math.max(0, value));
  const percent = part === null ? undefined : Math.round(part * 100);
  return (
    <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}
         className={cx(css.track, part === null && css.running, className)}>
      <span className={css.fill} style={part === null ? undefined : { width: `${part * 100}%` }} />
    </div>
  );
}
