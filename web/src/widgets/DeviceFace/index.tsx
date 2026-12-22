// The frame of a point from the front, where it stands on the wall: every post of it (a socket
// with its pins and earth clips, a switch key — split when it has two keys, internet and TV jacks, a floor heating
// thermostat), the back boxes behind them dashed, the frame size and the post pitch to scale; the
// wall start, its end (when the build knows the wall length) and the floor closer than they
// are, with the distances to the frame centre as numbers. Posts of the other points of the frame are dimmed. Shown in the hint of every point
// that stands in a frame, at the cursor and pinned (decision 2026-12-22, replaced the frame scheme)

import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { cx } from "@/shared/cx";
import type { PointBlock as Block } from "@/shared/types";
import { framePosts, type FramePost } from "./posts";
import { BOX, PITCH, frameFace } from "./face";
import css from "./DeviceFace.module.scss";

const PAD = 4, DIM = 16;  // room around the frame and for the dimension lines, mm
const GAP = 22;           // the wall start and the floor are drawn this close; their distances are numbers
const PX_PER_MM = 1.35;   // a one-post frame about 115 px wide; longer ones fit the hint

// One post, its centre at (x, y), mm
function Device({ post, x, y }: { post: FramePost; x: number; y: number }): ReactNode {
  const plate = (s: number, r = 4) => <rect className={css.part} x={x - s / 2} y={y - s / 2} width={s} height={s} rx={r} />;
  const label = (v: string, dy: number) => <text className={css.label} x={x} y={y + dy}>{v}</text>;
  switch (post.type) {
    case "switch":
    case "pass_switch":
    case "cross_switch": {
      const k = 29;  // half the key
      return (
        <>
          {plate(2 * k, 3)}
          {(post.keys ?? 1) > 1 && <path className={css.part} d={`M${x} ${y - k}V${y + k}`} />}
          {post.type === "pass_switch" && (
            // Two-way: arrows up and down on the key
            <path className={css.part} d={`M${x - 4} ${y + 15}l4 -4l4 4M${x - 4} ${y + 19}l4 4l4 -4`} />
          )}
          {post.type === "cross_switch" && (
            <path className={css.part} d={`M${x - 5} ${y + 12}l10 10M${x + 5} ${y + 12}l-10 10`} />
          )}
        </>
      );
    }
    case "data":
      return (
        <>
          {plate(50, 6)}
          {/* RJ45: the opening with the latch notch below */}
          <path className={css.part} d={`M${x - 7} ${y - 8}h14v10h-4v3h-6v-3h-4z`} />
          {label("LAN", 17)}
        </>
      );
    case "tv":
      return (
        <>
          {plate(50, 6)}
          <circle className={css.part} cx={x} cy={y - 3} r={6} />
          <circle className={css.pin} cx={x} cy={y - 3} r={1.2} />
          {label("TV", 17)}
        </>
      );
    case "thermostat":
      return (
        <>
          {plate(58, 4)}
          <rect className={css.part} x={x - 18} y={y - 18} width={36} height={20} rx={2} />
          <text className={css.label} x={x} y={y - 4}>t°</text>
          <circle className={css.part} cx={x - 9} cy={y + 15} r={3.5} />
          <circle className={css.part} cx={x + 9} cy={y + 15} r={3.5} />
        </>
      );
    default:
      // Socket with earth (Schuko): the round recess, two pin holes 19 mm apart, clips above and below
      return (
        <>
          {plate(50, 8)}
          <circle className={css.part} cx={x} cy={y} r={19} />
          <circle className={css.pin} cx={x - 9.5} cy={y} r={2.4} />
          <circle className={css.pin} cx={x + 9.5} cy={y} r={2.4} />
          <rect className={css.pin} x={x - 3} y={y - 19} width={6} height={3} />
          <rect className={css.pin} x={x - 3} y={y + 16} width={6} height={3} />
        </>
      );
  }
}

export function DeviceFace({ block }: { block: Block }) {
  const { t } = useTranslation();
  const posts = framePosts(block);
  const { width: w, height: h, centers } = frameFace(posts);
  const cy = h / 2, below = h + DIM * 0.6, right = w + DIM * 0.6;
  const top = centers.length > 1 ? DIM : PAD;  // the pitch is dimensioned over the frame
  // The wall start on the left and the floor below, closer than they are: the distances are numbers
  const corner = -GAP, floor = h + GAP + DIM, along = h + DIM + 6, up = w + DIM + 8;
  // The wall end on the right, when the build knows the wall length
  const end = block.length != null ? up + 12 : null;
  const left = corner - PAD, vw = (end ?? up + 8) + PAD - left, vh = floor + PAD + top;
  return (
    <figure className={css.face}>
      <svg viewBox={`${left} ${-top} ${vw} ${vh}`} role="img" style={{ maxWidth: vw * PX_PER_MM }}
           aria-label={t("tip.face.aria", { n: posts.length, w, h, x: block.x, y: block.y })}>
        <path className={css.wall} d={end != null ? `M${corner} ${-top}V${floor}H${end}V${-top}` : `M${corner} ${-top}V${floor}H${up + 8}`} />
        <rect className={css.frame} x={0} y={0} width={w} height={h} rx={8} />
        {centers.map((x, k) => (
          <g key={k} className={cx(!posts[k].own && css.other)}>
            <circle className={css.box} cx={x} cy={cy} r={BOX / 2} />
            <Device post={posts[k]} x={x} y={cy} />
          </g>
        ))}
        {/* Width under the frame, height to its right; the pitch over the first two posts */}
        <path className={css.dim} d={`M0 ${h + 2}V${below + 2}M${w} ${h + 2}V${below + 2}M0 ${below}H${w}`} />
        <text className={css.size} x={w / 2} y={below - 2}>{w}</text>
        <path className={css.dim} d={`M${w + 2} 0H${right + 2}M${w + 2} ${h}H${right + 2}M${right} 0V${h}`} />
        <text className={css.size} x={right - 2} y={cy} transform={`rotate(-90 ${right - 2} ${cy})`}>{h}</text>
        {centers.length > 1 && (
          <>
            <path className={css.dim} d={`M${centers[0]} -2V${-DIM * 0.6 - 2}M${centers[1]} -2V${-DIM * 0.6 - 2}M${centers[0]} ${-DIM * 0.6}H${centers[1]}`} />
            <text className={css.size} x={(centers[0] + centers[1]) / 2} y={-DIM * 0.6 - 2}>{PITCH}</text>
          </>
        )}
        {/* From the wall start to the frame centre and from the floor to it, as on the elevation */}
        <path className={css.place} d={`M${corner} ${along}H${w / 2}M${w / 2} ${below + 2}V${along + 2}`} />
        <text className={css.where} x={(corner + w / 2) / 2} y={along - 2}>{t("tip.mm", { v: block.x })}</text>
        {end != null && (
          <>
            <path className={css.place} d={`M${w / 2} ${along}H${end}`} />
            <text className={css.where} x={(w / 2 + end) / 2} y={along - 2}>{t("tip.mm", { v: block.length! - block.x })}</text>
          </>
        )}
        <path className={css.place} d={`M${w} ${cy}H${up + 2}M${up} ${cy}V${floor}`} />
        <text className={css.where} x={up - 2} y={(cy + floor) / 2} transform={`rotate(-90 ${up - 2} ${(cy + floor) / 2})`}>
          {t("tip.mm", { v: block.y })}
        </text>
      </svg>
    </figure>
  );
}
