// "Delete account" without the API: type the e-mail (ivan@example.com) or the phone to switch the
// button on; the request is faked — success, the text does not match (422), a firm owner (409)
import type { Meta, StoryObj } from "@storybook/react-vite";
import { AuthError } from "@/shared/auth";
import { DeleteAccount } from ".";

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

const meta = {
  title: "Widgets/DeleteAccount",
  component: DeleteAccount,
  args: {
    email: "ivan@example.com",
    phone: null,
    onClose: () => {},
    onDeleted: () => {},
    remove: async () => { await wait(600); },
  },
} satisfies Meta<typeof DeleteAccount>;

export default meta;
type Story = StoryObj<typeof meta>;

export const ByEmail: Story = {};
export const ByPhone: Story = { args: { email: null, phone: "+380501234567" } };
export const Mismatch: Story = { args: { remove: async () => { await wait(300); throw new AuthError(422, "не совпадает"); } } };
export const FirmOwner: Story = {
  args: { remove: async () => { await wait(300); throw new AuthError(409, "Сначала передайте фирму: в ней есть сотрудники и проекты"); } },
};
export const Dark: Story = { globals: { theme: "dark" } };
export const English: Story = { globals: { lang: "en" } };
