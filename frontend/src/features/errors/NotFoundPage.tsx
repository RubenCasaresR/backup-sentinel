import { ArrowLeft, Compass } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { Card, CardBody } from '@/components/ui/Card';

export function NotFoundPage() {
  useDocumentTitle('Página no encontrada');
  return (
    <div className="flex min-h-[60vh] items-center justify-center">
      <Card className="w-full max-w-lg">
        <CardBody className="py-12 text-center">
          <span className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-accent/10 text-accent">
            <Compass className="h-7 w-7" aria-hidden="true" />
          </span>
          <p className="mt-5 text-xs font-semibold uppercase tracking-[0.18em] text-muted">Error 404</p>
          <h1 className="mt-2 text-2xl font-semibold text-ink">Esta ruta no existe</h1>
          <p className="mx-auto mt-2 max-w-sm text-sm leading-6 text-muted">El enlace puede estar incompleto o la sección todavía no forma parte de esta fase.</p>
          <Link to="/dashboard" className="btn-primary mt-6"><ArrowLeft className="h-4 w-4" aria-hidden="true" />Volver al dashboard</Link>
        </CardBody>
      </Card>
    </div>
  );
}
