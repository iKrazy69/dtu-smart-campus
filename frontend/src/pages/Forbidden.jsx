import { LinkButton } from '../components/ui/Button.jsx'
import { EmptyState } from '../components/ui/States.jsx'

export default function Forbidden() {
  return (
    <EmptyState
      title="You do not have access to this page"
      description="Your role does not include this feature. Ask an administrator if you think this is wrong."
      action={<LinkButton to="/dashboard">Back to dashboard</LinkButton>}
    />
  )
}
