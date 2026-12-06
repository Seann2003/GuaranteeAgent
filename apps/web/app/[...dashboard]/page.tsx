import { notFound } from "next/navigation";
import { Dashboard } from "../ui/dashboard";

export default async function Page({ params }: { params: Promise<{ dashboard: string[] }> }) {
  const { dashboard: [section, agent, extra] } = await params;
  if (extra || (section === "agents" ? !agent : agent || !["overview", "network", "compare", "risk-lab", "settlement", "settings"].includes(section))) {
    notFound();
  }
  return <Dashboard key={section + (agent ?? "")} section={section} agentId={agent} />;
}
