import { LinkButton } from '../components/ui/Button.jsx'

const FEATURES = [
  ['No double bookings', 'Overlapping bookings are refused by the database itself, even when two people click at the same moment.'],
  ['Live availability', 'See free, booked and blocked slots for any room, lab, court or piece of equipment.'],
  ['Fair waitlist', 'Join the queue for a full slot and get an offer automatically when it frees up.'],
  ['QR check-in', 'Show a QR code at the door; no-shows are released automatically.'],
  ['Approvals', 'Halls that need approval go to their managers, who approve or reject in one click.'],
  ['Analytics', 'Utilisation, peak hours, cancellations and no-shows from real booking data.'],
]

export default function Landing() {
  return (
    <div>
      <section className="bg-gradient-to-b from-brand-50 to-slate-50">
        <div className="mx-auto max-w-6xl px-4 py-20 sm:px-6 lg:py-28">
          <p className="text-sm font-semibold uppercase tracking-wide text-brand-700">Campus resource booking</p>
          <h1 className="mt-3 max-w-3xl text-4xl font-semibold tracking-tight text-slate-900 sm:text-5xl">
            Book classrooms, halls, labs and courts without the spreadsheet chaos.
          </h1>
          <p className="mt-5 max-w-2xl text-lg text-slate-600">
            One place for students to find and book shared spaces, for managers to look after them, and for administrators to see how they are used.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <LinkButton to="/register" size="lg">Create a student account</LinkButton>
            <LinkButton to="/login" size="lg" variant="secondary">Sign in</LinkButton>
          </div>
        </div>
      </section>
      <section className="mx-auto max-w-6xl px-4 py-16 sm:px-6">
        <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map(([title, text]) => (
            <div key={title} className="rounded-xl border border-slate-200 bg-white p-5">
              <h2 className="font-semibold text-slate-900">{title}</h2>
              <p className="mt-2 text-sm text-slate-600">{text}</p>
            </div>
          ))}
        </div>
      </section>
    </div>
  )
}
