import MobileShell from "../../components/shell/MobileShell";
import "../mobile2.css";

export default function MobileLayout({ children }: { children: React.ReactNode }) {
  return <MobileShell>{children}</MobileShell>;
}