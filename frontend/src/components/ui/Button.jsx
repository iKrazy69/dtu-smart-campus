import { Link } from 'react-router'
import { buttonClasses } from './buttonClasses.js'
import { Spinner } from './States.jsx'

export function Button({ variant, size, loading = false, className = '', children, disabled, type = 'button', ...props }) {
  return (
    <button type={type} className={buttonClasses(variant, size, className)} disabled={disabled || loading} {...props}>
      {loading && <Spinner size="sm" />}
      {children}
    </button>
  )
}

export function LinkButton({ variant, size, className = '', children, ...props }) {
  return (
    <Link className={buttonClasses(variant, size, className)} {...props}>
      {children}
    </Link>
  )
}
