import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { BackupTrend } from '@/types/api';
import { formatNumber } from '@/lib/format';

const tooltipStyle = {
  backgroundColor: 'rgb(var(--color-surface))',
  border: '1px solid rgb(var(--color-line))',
  borderRadius: '12px',
  boxShadow: '0 18px 50px -24px rgb(2 8 20 / 0.55)',
  color: 'rgb(var(--color-ink))',
  fontSize: '12px',
};

function shortDay(value: string): string {
  const date = new Date(`${value}T12:00:00Z`);
  return new Intl.DateTimeFormat('es-MX', { weekday: 'short', day: '2-digit' }).format(date);
}

export function BackupTrendChart({ data }: { data: BackupTrend[] }) {
  return (
    <div className="h-64 w-full" role="img" aria-label="Tendencia de trabajos completados y artefactos creados en los últimos días">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 8, right: 8, left: -24, bottom: 0 }}>
          <defs>
            <linearGradient id="completedGradient" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor="rgb(var(--color-accent))" stopOpacity={0.35} />
              <stop offset="95%" stopColor="rgb(var(--color-accent))" stopOpacity={0} />
            </linearGradient>
            <linearGradient id="artifactGradient" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor="rgb(var(--color-success))" stopOpacity={0.28} />
              <stop offset="95%" stopColor="rgb(var(--color-success))" stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid stroke="rgb(var(--color-line))" strokeDasharray="3 6" vertical={false} />
          <XAxis
            dataKey="day"
            tickFormatter={shortDay}
            tick={{ fill: 'rgb(var(--color-muted))', fontSize: 11 }}
            axisLine={false}
            tickLine={false}
            dy={8}
          />
          <YAxis
            allowDecimals={false}
            tick={{ fill: 'rgb(var(--color-muted))', fontSize: 11 }}
            axisLine={false}
            tickLine={false}
            width={44}
          />
          <Tooltip
            contentStyle={tooltipStyle}
            labelFormatter={(value) => shortDay(String(value))}
            formatter={(value: number, name: string) => [formatNumber(value), name]}
          />
          <Area
            type="monotone"
            dataKey="completed_jobs"
            name="Trabajos completados"
            stroke="rgb(var(--color-accent))"
            fill="url(#completedGradient)"
            strokeWidth={2.5}
            dot={{ r: 2.5, fill: 'rgb(var(--color-accent))', strokeWidth: 0 }}
            activeDot={{ r: 4 }}
          />
          <Area
            type="monotone"
            dataKey="artifacts_created"
            name="Artefactos creados"
            stroke="rgb(var(--color-success))"
            fill="url(#artifactGradient)"
            strokeWidth={2}
            dot={{ r: 2, fill: 'rgb(var(--color-success))', strokeWidth: 0 }}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

export interface DonutDatum {
  name: string;
  value: number;
  color: string;
}

export function ResultDonut({ data, totalLabel }: { data: DonutDatum[]; totalLabel?: string }) {
  const total = data.reduce((sum, item) => sum + item.value, 0);
  return (
    <div className="grid items-center gap-4 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <div className="relative h-48" role="img" aria-label="Distribución de resultados">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={data}
              dataKey="value"
              nameKey="name"
              innerRadius={57}
              outerRadius={78}
              stroke="rgb(var(--color-surface))"
              strokeWidth={4}
              paddingAngle={3}
            >
              {data.map((entry) => (
                <Cell key={entry.name} fill={entry.color} />
              ))}
            </Pie>
            <Tooltip contentStyle={tooltipStyle} formatter={(value: number, name: string) => [`${formatNumber(value)}`, name]} />
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-2xl font-semibold text-ink">{formatNumber(total)}</span>
          <span className="text-[0.65rem] uppercase tracking-wide text-muted">{totalLabel ?? 'registros'}</span>
        </div>
      </div>
      <div className="space-y-2.5">
        {data.map((item) => (
          <div key={item.name} className="flex items-center justify-between gap-3 text-sm">
            <span className="flex min-w-0 items-center gap-2 text-muted">
              <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: item.color }} />
              <span className="truncate">{item.name}</span>
            </span>
            <span className="font-semibold text-ink">{formatNumber(item.value)}</span>
          </div>
        ))}
        {total === 0 ? <p className="text-xs text-muted">Sin datos en el periodo.</p> : null}
      </div>
    </div>
  );
}

export function UsageBars({
  data,
}: {
  data: Array<{ name: string; total: number; verified: number }>;
}) {
  return (
    <div className="h-72 w-full" role="img" aria-label="Uso de almacenamiento por sistema">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 4, right: 16, left: 8, bottom: 0 }}>
          <CartesianGrid stroke="rgb(var(--color-line))" strokeDasharray="3 6" horizontal={false} />
          <XAxis
            type="number"
            tickFormatter={(value: number) => `${(value / 1024 ** 3).toFixed(0)} GiB`}
            tick={{ fill: 'rgb(var(--color-muted))', fontSize: 11 }}
            axisLine={false}
            tickLine={false}
          />
          <YAxis
            type="category"
            dataKey="name"
            width={112}
            tick={{ fill: 'rgb(var(--color-muted))', fontSize: 11 }}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip
            contentStyle={tooltipStyle}
            formatter={(value: number, name: string) => [`${(value / 1024 ** 3).toFixed(2)} GiB`, name]}
          />
          <Bar dataKey="total" name="Total" fill="rgb(var(--color-accent) / 0.35)" radius={[0, 6, 6, 0]} />
          <Bar dataKey="verified" name="Verificado" fill="rgb(var(--color-success))" radius={[0, 6, 6, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
