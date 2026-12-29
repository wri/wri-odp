import { describe, expect, it } from 'vitest';
import { PasswordSchema, passwordPolicyError } from '../src/schema/password.schema';
import { ResetPasswordSchema } from '../src/schema/auth.schema';

describe('password policy', () => {
    it('rejects the previous 8-digit minimum', () => {
        expect(passwordPolicyError('12345678')).toBe(
            'Password must be at least 12 characters'
        );
        expect(PasswordSchema.safeParse('12345678').success).toBe(false);
    });

    it('rejects a 12-digit numeric password', () => {
        expect(passwordPolicyError('123456789012')).toBe(
            'Password cannot be only numbers'
        );
    });

    it('accepts a 12-character passphrase', () => {
        expect(passwordPolicyError('correct-horse')).toBeNull();
        expect(PasswordSchema.safeParse('correct-horse').success).toBe(true);
    });

    it('applies the policy on password reset', () => {
        const result = ResetPasswordSchema.safeParse({
            password: '12345678',
            confirm_password: '12345678',
            reset_key: 'reset',
            id: 'user-1',
        });
        expect(result.success).toBe(false);
    });
});
