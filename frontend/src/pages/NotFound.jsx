import { LinkButton } from '../components/ui/Button.jsx'
import { EmptyState } from '../components/ui/States.jsx'

export default function NotFound() {
  return <EmptyState title="Page not found" description="The page you are looking for does not exist." action={<LinkButton to="/dashboard">Go to dashboard</LinkButton>} />
}
