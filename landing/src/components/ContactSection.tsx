import { useEffect, useRef, useState, type FormEvent } from 'react';
import { AlertCircle, ArrowUpRight, Loader2, Mail, ShieldAlert } from 'lucide-react';
import {
  CONTACT_EMAIL,
  CONTACT_ISSUES_URL,
  CONTACT_MAINTAINER,
  CONTACT_SECURITY_URL,
} from '../data/novaData';
import { trackEvent } from '../utils/analytics';
import { buildRouteHref, type AppRoute } from '../utils/routing';
import { AnimatedHeading } from './AnimatedHeading';

interface ContactSectionProps {
  onNavigate: (route: AppRoute, hash?: string) => void;
  requestedTopic?: { topic: string; seq: number } | null;
}

interface FormValues {
  name: string;
  email: string;
  topic: string;
  message: string;
  consent: boolean;
}

type FormErrors = Partial<Record<keyof FormValues, string>>;

const INITIAL_VALUES: FormValues = {
  name: '',
  email: '',
  topic: 'Support & installation',
  message: '',
  consent: false,
};

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

function validateForm(values: FormValues): FormErrors {
  const errors: FormErrors = {};
  if (values.name.trim().length < 2) {
    errors.name = 'Enter your name (at least 2 characters).';
  }
  if (!EMAIL_PATTERN.test(values.email.trim())) {
    errors.email = 'Enter a valid email address (for example, name@domain.com).';
  }
  if (values.message.trim().length < 12) {
    errors.message = 'Provide at least 12 characters describing your question or issue.';
  }
  if (!values.consent) {
    errors.consent = 'Confirm you have read the Privacy Policy before sending.';
  }
  return errors;
}

export function ContactSection({ onNavigate, requestedTopic }: ContactSectionProps) {
  const [values, setValues] = useState<FormValues>(INITIAL_VALUES);
  const [touched, setTouched] = useState<Partial<Record<keyof FormValues, boolean>>>({});
  const [errors, setErrors] = useState<FormErrors>({});
  const [submitAttempted, setSubmitAttempted] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (!requestedTopic?.topic) return;
    setValues((prev) => ({ ...prev, topic: requestedTopic.topic }));
  }, [requestedTopic]);

  const nameRef = useRef<HTMLInputElement | null>(null);
  const emailRef = useRef<HTMLInputElement | null>(null);
  const messageRef = useRef<HTMLTextAreaElement | null>(null);
  const consentRef = useRef<HTMLInputElement | null>(null);

  const updateField = <K extends keyof FormValues>(key: K, value: FormValues[K]) => {
    const nextValues = { ...values, [key]: value };
    setValues(nextValues);
    if (touched[key] || submitAttempted) {
      const nextErrors = validateForm(nextValues);
      setErrors((prev) => ({ ...prev, [key]: nextErrors[key] }));
    }
  };

  const handleBlur = (key: keyof FormValues) => {
    setTouched((prev) => ({ ...prev, [key]: true }));
    const nextErrors = validateForm(values);
    setErrors((prev) => ({ ...prev, [key]: nextErrors[key] }));
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;

    setSubmitAttempted(true);
    const nextErrors = validateForm(values);
    setErrors(nextErrors);

    const firstErrorKey = (['name', 'email', 'message', 'consent'] as const).find(
      (k) => Boolean(nextErrors[k])
    );

    if (firstErrorKey) {
      trackEvent('contact_form_validation_error', { first_field: firstErrorKey });
      if (firstErrorKey === 'name') nameRef.current?.focus();
      else if (firstErrorKey === 'email') emailRef.current?.focus();
      else if (firstErrorKey === 'message') messageRef.current?.focus();
      else if (firstErrorKey === 'consent') consentRef.current?.focus();
      return;
    }

    setIsSubmitting(true);
    trackEvent('contact_form_submit', { topic: values.topic });

    window.setTimeout(() => {
      try {
        window.sessionStorage.setItem(
          'nova_thank_you_receipt',
          JSON.stringify({
            kind: 'contact',
            name: values.name.trim(),
            email: values.email.trim(),
            topic: values.topic,
            message: values.message.trim(),
            submittedAt: new Date().toISOString(),
          })
        );
      } catch {
        // Ignore sessionStorage restrictions
      }
      setIsSubmitting(false);
      setValues(INITIAL_VALUES);
      setTouched({});
      setErrors({});
      setSubmitAttempted(false);
      onNavigate('/thank-you');
    }, 650);
  };

  const errorCount = Object.values(errors).filter(Boolean).length;

  return (
    <section id="contact" className="section section--compact" aria-labelledby="contact-heading">
      <div className="container split-studio js-reveal">
        <div className="contact-info">
          <AnimatedHeading
            as="h2"
            id="contact-heading"
            text="Direct maintainer contact and support."
            highlightWords={['contact', 'support.']}
          />
          <p className="lead" style={{ color: 'var(--color-muted)' }}>
            Reach {CONTACT_MAINTAINER} for setup help, Windows automation bug reports, or private security disclosures.
          </p>

          <dl className="contact-list">
            <div className="contact-item">
              <dt>Maintainer</dt>
              <dd>{CONTACT_MAINTAINER}</dd>
            </div>
            <div className="contact-item">
              <dt>Direct email</dt>
              <dd>
                <a href={`mailto:${CONTACT_EMAIL}`} className="contact-link">
                  <Mail size={16} strokeWidth={1.75} aria-hidden="true" />
                  <span>{CONTACT_EMAIL}</span>
                </a>
              </dd>
            </div>
            <div className="contact-item">
              <dt>Security reports</dt>
              <dd>
                <a
                  href={CONTACT_SECURITY_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="contact-link"
                >
                  <ShieldAlert size={16} strokeWidth={1.75} aria-hidden="true" />
                  <span>GitHub Private Advisory</span>
                  <ArrowUpRight size={14} strokeWidth={1.75} aria-hidden="true" />
                </a>
              </dd>
            </div>
            <div className="contact-item">
              <dt>Bug tracker</dt>
              <dd>
                <a
                  href={CONTACT_ISSUES_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="contact-link"
                >
                  <span>github.com/Sachinxcode-01/Nova-Voice-Assistant/issues</span>
                  <ArrowUpRight size={14} strokeWidth={1.75} aria-hidden="true" />
                </a>
              </dd>
            </div>
          </dl>
        </div>

        <form
          className="contact-form"
          onSubmit={handleSubmit}
          noValidate
          aria-busy={isSubmitting}
          aria-label="Contact Sachin about Nova Voice Assistant"
        >
          {submitAttempted && errorCount > 0 && (
            <div className="form-alert" role="alert">
              <AlertCircle size={18} strokeWidth={1.75} aria-hidden="true" />
              <span>
                Please fix {errorCount === 1 ? 'the highlighted field' : `${errorCount} highlighted fields`} below before sending.
              </span>
            </div>
          )}

          <div className="form-row-2">
            <div className="form-field">
              <label htmlFor="contact-name">Your name</label>
              <input
                ref={nameRef}
                id="contact-name"
                name="name"
                type="text"
                autoComplete="name"
                placeholder="Aarav Sharma"
                value={values.name}
                disabled={isSubmitting}
                aria-invalid={Boolean(errors.name)}
                aria-describedby={errors.name ? 'error-contact-name' : undefined}
                onChange={(e) => updateField('name', e.target.value)}
                onBlur={() => handleBlur('name')}
              />
              {errors.name && (
                <span id="error-contact-name" className="field-error">
                  {errors.name}
                </span>
              )}
            </div>

            <div className="form-field">
              <label htmlFor="contact-email">Email address</label>
              <input
                ref={emailRef}
                id="contact-email"
                name="email"
                type="email"
                autoComplete="email"
                placeholder="you@example.com"
                value={values.email}
                disabled={isSubmitting}
                aria-invalid={Boolean(errors.email)}
                aria-describedby={errors.email ? 'error-contact-email' : undefined}
                onChange={(e) => updateField('email', e.target.value)}
                onBlur={() => handleBlur('email')}
              />
              {errors.email && (
                <span id="error-contact-email" className="field-error">
                  {errors.email}
                </span>
              )}
            </div>
          </div>

          <div className="form-field">
            <label htmlFor="contact-topic">Topic</label>
            <select
              id="contact-topic"
              name="topic"
              value={values.topic}
              disabled={isSubmitting}
              onChange={(e) => updateField('topic', e.target.value)}
            >
              <option value="Support & installation">Support &amp; installation</option>
              <option value="Mobile feature request">Mobile edition &amp; early interest</option>
              <option value="Bug report">Bug report</option>
              <option value="Security disclosure">Security disclosure</option>
              <option value="General inquiry">General inquiry</option>
            </select>
          </div>

          <div className="form-field">
            <label htmlFor="contact-message">Message</label>
            <textarea
              ref={messageRef}
              id="contact-message"
              name="message"
              rows={4}
              placeholder="Include your Windows version, Python/installer context, or question..."
              value={values.message}
              disabled={isSubmitting}
              aria-invalid={Boolean(errors.message)}
              aria-describedby={errors.message ? 'error-contact-message' : undefined}
              onChange={(e) => updateField('message', e.target.value)}
              onBlur={() => handleBlur('message')}
            />
            {errors.message && (
              <span id="error-contact-message" className="field-error">
                {errors.message}
              </span>
            )}
          </div>

          <div className="form-field">
            <label className="checkbox-row">
              <input
                ref={consentRef}
                type="checkbox"
                checked={values.consent}
                disabled={isSubmitting}
                aria-invalid={Boolean(errors.consent)}
                aria-describedby={errors.consent ? 'error-contact-consent' : undefined}
                onChange={(e) => updateField('consent', e.target.checked)}
                onBlur={() => handleBlur('consent')}
              />
              <span>
                I understand my message details are prepared for direct contact under the{' '}
                <a
                  href={buildRouteHref('/privacy')}
                  onClick={(e) => {
                    e.preventDefault();
                    onNavigate('/privacy');
                  }}
                >
                  Privacy Policy
                </a>
                .
              </span>
            </label>
            {errors.consent && (
              <span id="error-contact-consent" className="field-error">
                {errors.consent}
              </span>
            )}
          </div>

          <div className="form-actions">
            <button type="submit" className="btn btn--primary" disabled={isSubmitting}>
              {isSubmitting ? (
                <>
                  <Loader2 size={18} strokeWidth={1.75} className="icon-spin" aria-hidden="true" />
                  <span>Sending inquiry...</span>
                </>
              ) : (
                <span>Send message</span>
              )}
            </button>
          </div>
        </form>
      </div>
    </section>
  );
}
