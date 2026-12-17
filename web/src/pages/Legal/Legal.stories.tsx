// Site documents (/privacy, /terms) as the page shows them: the draft note on top, sections from
// the dictionary; the language switch on the page and the toolbar's language both work
import type { Meta, StoryObj } from "@storybook/react-vite";
import { Legal } from ".";

const meta = {
  title: "Pages/Legal",
  component: Legal,
  args: { doc: "privacy" },
  parameters: { layout: "fullscreen" },
} satisfies Meta<typeof Legal>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Privacy: Story = {};
export const Terms: Story = { args: { doc: "terms" } };
export const PrivacyDark: Story = { globals: { theme: "dark" } };
export const TermsUkrainian: Story = { args: { doc: "terms" }, globals: { lang: "uk" } };
export const PrivacyEnglish: Story = { globals: { lang: "en" } };
