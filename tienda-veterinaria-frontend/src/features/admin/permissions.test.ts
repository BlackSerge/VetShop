import { describe, expect, it } from 'vitest';
import { accountPermissions } from './permissions';

const staff = { id: 1, is_superuser: false };
const root = { id: 2, is_superuser: true };
const customer = { id: 10, is_staff: false, is_superuser: false };
const otherStaff = { id: 11, is_staff: true, is_superuser: false };

describe('accountPermissions', () => {
  it('lets staff manage customers but never grant staff access', () => {
    expect(accountPermissions(staff, customer)).toMatchObject({ canEdit: true, canDelete: true, canToggleActive: true, canToggleStaff: false });
  });

  it('keeps staff away from other privileged accounts', () => {
    const can = accountPermissions(staff, otherStaff);
    expect(can).toMatchObject({ canEdit: false, canDelete: false, canToggleActive: false });
    expect(can.reason).toMatch(/superusuario/);
  });

  it('lets a superuser manage staff but not lock themselves out', () => {
    expect(accountPermissions(root, otherStaff)).toMatchObject({ canEdit: true, canDelete: true, canToggleStaff: true });
    expect(accountPermissions(root, { id: 2, is_staff: true, is_superuser: true })).toMatchObject({
      canEdit: true,
      canDelete: false,
      canToggleActive: false,
      canToggleStaff: false,
    });
  });
});
