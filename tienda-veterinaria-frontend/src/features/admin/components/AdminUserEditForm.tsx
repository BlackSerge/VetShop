import { FormEvent, useState } from 'react';
import { toast } from 'react-toastify';
import adminService from '../services/adminService';
import AdminFormInput from './AdminFormInput';
import AdminFormCheckbox from './AdminFormCheckbox';
import type { AccountPermissions } from '../permissions';
import type { AdminUserDetail, UserFormState } from '../types';
import { getErrorMessage } from '@/utils/errorHandler';

interface AdminUserEditFormProps {
  user: AdminUserDetail;
  can: AccountPermissions;
  onSaved: () => void;
  onCancel: () => void;
}

type EditableFields = Required<Pick<UserFormState, 'first_name' | 'last_name' | 'email' | 'is_active' | 'is_vip' | 'is_staff'>>;

/** Edición de una cuenta desde el panel. Solo envía los campos que han cambiado y los que la persona puede tocar. */
export default function AdminUserEditForm({ user, can, onSaved, onCancel }: AdminUserEditFormProps) {
  const initial: EditableFields = {
    first_name: user.first_name ?? '',
    last_name: user.last_name ?? '',
    email: user.email,
    is_active: user.is_active ?? true,
    is_vip: user.is_vip ?? false,
    is_staff: user.is_staff ?? false,
  };
  const [form, setForm] = useState<EditableFields>(initial);
  const [saving, setSaving] = useState(false);

  const set = <K extends keyof EditableFields>(key: K, value: EditableFields[K]) => setForm((prev) => ({ ...prev, [key]: value }));

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const allowed: (keyof EditableFields)[] = ['first_name', 'last_name', 'email', 'is_vip'];
    if (can.canToggleActive) allowed.push('is_active');
    if (can.canToggleStaff) allowed.push('is_staff');
    const changes = Object.fromEntries(allowed.filter((k) => form[k] !== initial[k]).map((k) => [k, form[k]])) as Partial<UserFormState>;

    if (Object.keys(changes).length === 0) {
      onCancel();
      return;
    }
    setSaving(true);
    try {
      await adminService.updateUser(user.id, changes);
      toast.success('Cuenta actualizada.');
      onSaved();
    } catch (err) {
      toast.error(getErrorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={onSubmit} className="grid gap-5" aria-label="Editar cuenta">
      <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
        <AdminFormInput label="Nombre" name="first_name" value={form.first_name} onChange={(e) => set('first_name', e.target.value)} />
        <AdminFormInput label="Apellidos" name="last_name" value={form.last_name} onChange={(e) => set('last_name', e.target.value)} />
      </div>
      <AdminFormInput label="Correo electrónico" name="email" type="email" value={form.email} required onChange={(e) => set('email', e.target.value)} />
      <div className="grid gap-3">
        <AdminFormCheckbox label="Cliente VIP" name="is_vip" checked={form.is_vip} onChange={(e) => set('is_vip', e.target.checked)} />
        {can.canToggleActive && (
          <AdminFormCheckbox label="Cuenta activa" name="is_active" checked={form.is_active} onChange={(e) => set('is_active', e.target.checked)} />
        )}
        {can.canToggleStaff && (
          <AdminFormCheckbox label="Acceso de staff" name="is_staff" checked={form.is_staff} onChange={(e) => set('is_staff', e.target.checked)} />
        )}
      </div>
      <div className="flex justify-end gap-2 border-t border-line pt-5">
        <button
          type="button"
          onClick={onCancel}
          className="inline-flex h-10 items-center rounded-sm border border-line-strong px-4 text-sm font-semibold text-ink hover:bg-sunken"
        >
          Cancelar
        </button>
        <button
          type="submit"
          disabled={saving}
          className="inline-flex h-10 items-center rounded-sm bg-brand px-4 text-sm font-semibold text-on-brand hover:bg-brand-hover disabled:cursor-not-allowed disabled:opacity-60"
        >
          {saving ? 'Guardando…' : 'Guardar cambios'}
        </button>
      </div>
    </form>
  );
}
