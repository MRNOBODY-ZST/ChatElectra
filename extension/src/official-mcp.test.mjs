import { afterEach, describe, expect, it, vi } from 'vitest';
import { resolveCli } from '../scripts/official-mcp.mjs';

describe('official MCP executable discovery', () => {
  afterEach(() => vi.unstubAllEnvs());

  it('respects explicit paths and the environment override before testing the application bundle', () => {
    const exists = vi.fn(() => true);
    vi.stubEnv('CHATELECTRA_LCEDA_CLI', '/opt/tool');
    expect(resolveCli('/local/cli', 'darwin', exists)).toBe('/local/cli');
    expect(resolveCli('lceda-pro', 'darwin', exists)).toBe('/opt/tool');
    expect(exists).not.toHaveBeenCalled();
  });

  it('finds the macOS app only when installed and preserves PATH resolution otherwise', () => {
    vi.stubEnv('CHATELECTRA_LCEDA_CLI', undefined);
    const binary = '/Applications/嘉立创EDA(专业版).app/Contents/MacOS/LCEDA-Pro';
    const exists = vi.fn(p => p === binary);
    for (const platform of ['win32', 'linux']) expect(resolveCli('lceda-pro', platform, exists)).toBe('lceda-pro');
    expect(exists).not.toHaveBeenCalled();
    expect(resolveCli('lceda-pro', 'darwin', exists)).toBe(binary);
    expect(resolveCli('lceda-pro', 'darwin', () => false)).toBe('lceda-pro');
  });
});
