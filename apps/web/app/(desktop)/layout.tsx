import AdminShell from "../../components/shell/AdminShell";
import "../assistant.css";

export default function DesktopLayout({ children }: { children: React.ReactNode }) {
  return <AdminShell>{children}</AdminShell>;
}
