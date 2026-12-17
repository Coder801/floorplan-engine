import type { Meta, StoryObj } from "@storybook/react-vite";
import { LoginScreen } from "./LoginScreen";

const no = () => undefined;
const meta: Meta<typeof LoginScreen> = {
  title: "Pages/Gate", component: LoginScreen,
  args: { token: null, invite: null, error: null, busy: false, brand: <b>Shtroba</b>, onDone: no, onCode: no, onDev: no, onVisitor: no },
};
export default meta;
type Story = StoryObj<typeof LoginScreen>;

export const Tabbed: Story = { args: { me: { auth: true, upload: true, telegram: true, email: true } } };
export const CodeRevoked: Story = { args: { me: { auth: true, upload: true, telegram: true, email: true, code_revoked: true } } };
export const NoUpload: Story = { args: { me: { auth: true, telegram: true, google: true, email: true } } };
export const Invited: Story = {
  args: { me: { auth: true, upload: true, telegram: true, email: true }, token: "tok", invite: { role: "client", project: "Квартира 42" } },
};
