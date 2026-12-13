/**
 * Qué puede hacer la persona conectada con una cuenta, con las mismas reglas que aplica el backend
 * (CanManageAccount y validate_is_staff): el staff gestiona clientes; las cuentas de staff o superusuario solo las
 * gestiona un superusuario; nadie se desactiva, se quita el staff ni se elimina a sí mismo desde el panel.
 */
interface Actor {
  id: number;
  is_superuser?: boolean;
}

interface Account {
  id: number;
  is_staff?: boolean;
  is_superuser?: boolean;
}

export interface AccountPermissions {
  canEdit: boolean;
  canToggleActive: boolean;
  canDelete: boolean;
  canToggleStaff: boolean;
  /** Por qué no se puede gestionar la cuenta, para mostrarlo en la interfaz. */
  reason: string | null;
}

export const accountPermissions = (me: Actor | null | undefined, target: Account): AccountPermissions => {
  const isSelf = !!me && me.id === target.id;
  const privileged = !!(target.is_staff || target.is_superuser);
  const canManage = !!me?.is_superuser || !privileged;
  return {
    canEdit: canManage,
    canToggleActive: canManage && !isSelf,
    canDelete: canManage && !isSelf,
    canToggleStaff: !!me?.is_superuser && !isSelf,
    reason: !canManage
      ? 'Solo un superusuario puede gestionar cuentas de staff.'
      : isSelf
        ? 'No puedes bloquear ni eliminar tu propia cuenta.'
        : null,
  };
};
