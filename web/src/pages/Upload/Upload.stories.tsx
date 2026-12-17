import type { Meta, StoryObj } from "@storybook/react-vite";
import { Upload } from "./index";

const meta: Meta<typeof Upload> = { title: "Pages/Upload", component: Upload };
export default meta;

export const Code: StoryObj<typeof Upload> = {
  args: { initial: { project: "mr-1a2b3c4d", code: "K7Q2-MXAB", email: "ann@example.com", mailed: true } },
};
