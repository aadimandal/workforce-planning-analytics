import {defineConfig} from '@playwright/test';
import team from './playwright.team.config';

export default defineConfig({...team,testMatch:['competition-studio.spec.ts','security.spec.ts','cancellation.spec.ts']});
