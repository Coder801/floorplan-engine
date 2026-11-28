// Core joints of a box in the dialog: a light box with a one-gang switch, a small 80×80 box, a two-gang switch with a
// spare core and an assumption, a socket box, ten cables, dark and English; with the cards of a
// page — the cables open their routes, and the dialog opened on a route
import type { Meta, StoryObj } from "@storybook/react-vite";
import { COLORS, lightBox, manyWires, smallBox, socketBox, twoGangBox } from "@/widgets/BoxScheme/mock";
import { routeCards } from "@/widgets/CableRoute/mock";
import { BoxWires } from ".";

const box = lightBox();
const meta = {
  title: "Widgets/BoxWires",
  component: BoxWires,
  args: { start: { kind: "box", box }, colors: COLORS, onClose: () => {} },
} satisfies Meta<typeof BoxWires>;

export default meta;
type Story = StoryObj<typeof meta>;

const of = (b = lightBox()) => ({ start: { kind: "box" as const, box: b } });

export const OneGang: Story = {};

export const Small: Story = { args: of(smallBox()) };

export const TwoGang: Story = { args: of(twoGangBox()) };

export const Sockets: Story = { args: of(socketBox()) };

export const TenCables: Story = { args: of(manyWires()) };

export const Dark: Story = { args: of(twoGangBox()), globals: { theme: "dark" } };

export const English: Story = { args: of(twoGangBox()), globals: { lang: "en" } };

export const WithRoutes: Story = { args: { cards: routeCards() } };

export const Route: Story = { args: { start: { kind: "route", key: "point:p10" }, cards: routeCards() } };

export const RouteDark: Story = { args: { start: { kind: "route", key: "point:p10" }, cards: routeCards() }, globals: { theme: "dark" } };
