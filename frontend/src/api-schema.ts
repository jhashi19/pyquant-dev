// Generated from the FastAPI OpenAPI document.
export interface paths {
    "/api/v1/system/version": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Api Version */
        get: operations["getApiVersion"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/reference-sets": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Refs */
        get: operations["listRefSets"];
        put?: never;
        /** Create Ref */
        post: operations["createRefSet"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/reference-sets/{ref_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Ref Detail */
        get: operations["getRefSet"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/reference-sets/{ref_id}/validate": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Validate Ref */
        post: operations["validateRefSet"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/reference-sets/{ref_id}/publish": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Publish Ref */
        post: operations["publishRefSet"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/settings": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Settings */
        get: operations["listSettings"];
        put?: never;
        /** Create Setting */
        post: operations["createSetting"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/settings/{setting_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Setting */
        get: operations["getSetting"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/settings/{setting_id}/publish": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Publish Setting */
        post: operations["publishSetting"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/fixing-sets/{fixing_set_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Fixing */
        get: operations["getFixingSet"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/logic-versions/{logic_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Logic */
        get: operations["getLogicVersion"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/trades": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Trades */
        get: operations["listTrades"];
        put?: never;
        /** Create Trade */
        post: operations["createTrade"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/trades/{trade_id}/versions/{version_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Trade */
        get: operations["getTradeVersion"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Edit Trade */
        patch: operations["updateTradeDraft"];
        trace?: never;
    };
    "/api/v1/trades/{trade_id}/versions/{version_id}/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Preview */
        post: operations["previewTrade"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/trades/{trade_id}/versions/{version_id}/commit": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Commit Trade */
        post: operations["commitTrade"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/trades/{trade_id}/versions/{version_id}/discard": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Discard Trade */
        post: operations["discardTrade"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/imports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Create Import */
        post: operations["createImport"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/imports/{import_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Import */
        get: operations["getImport"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/quotes/{quote_version_id}/decisions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Decide */
        post: operations["decideQuote"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/quotes": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Quotes */
        get: operations["listQuotes"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/fixing-imports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Create Import */
        post: operations["createFixingImport"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/fixing-imports/{import_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Import */
        get: operations["getFixingImport"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/fixing-candidates": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Candidates */
        get: operations["listFixingCandidates"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/fixing-versions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Create Draft */
        post: operations["createFixingDraft"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/fixing-versions/{version_id}/confirm": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Confirm */
        post: operations["confirmFixing"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/fixing-versions/{version_id}/discard": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Discard */
        post: operations["discardFixing"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/fixings": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Fixings */
        get: operations["listFixings"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/fixing-versions/{version_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Version */
        get: operations["getFixingVersion"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/markets": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Markets */
        get: operations["listMarkets"];
        put?: never;
        /** Create Market */
        post: operations["createMarket"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/markets/{market_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Market */
        get: operations["getMarket"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/markets/{market_id}/quotes": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Replace */
        patch: operations["replaceMarketQuotes"];
        trace?: never;
    };
    "/api/v1/markets/{market_id}/fixing-set": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Resolve Fixings */
        post: operations["resolveBuildFixings"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/markets/{market_id}/builds": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Build */
        post: operations["startBuild"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/builds/{build_attempt_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Build */
        get: operations["getBuild"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/markets/{market_id}/qa": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Qa */
        post: operations["runMarketQa"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/markets/{market_id}/qa/{qa_id}/acknowledgements": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Ack */
        post: operations["ackWarning"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/markets/{market_id}/lock": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Lock */
        post: operations["lockMarket"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/markets/{market_id}/return-to-draft": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Return Draft */
        post: operations["returnMarketDraft"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/markets/{market_id}/discard": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Discard */
        post: operations["discardMarket"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/markets/{market_id}/clones": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Clone */
        post: operations["cloneMarket"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/markets/{market_id}/stop": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Stop */
        post: operations["stopMarket"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/fixing-requirements/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Preview Requirements */
        post: operations["previewFixingRequirements"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/contexts/pv": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Confirm */
        post: operations["confirmPv"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/contexts/{context_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Context */
        get: operations["getContext"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/jobs/pv": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Start Pv */
        post: operations["startPv"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/jobs/{source_job_id}/replays": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Replay */
        post: operations["replayJob"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/jobs/{job_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Job */
        get: operations["getJob"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/jobs/{job_id}/cancel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Cancel */
        post: operations["cancelJob"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/jobs/{job_id}/pv": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Results */
        get: operations["getPvResults"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/jobs/{job_id}/attempts/{attempt_id}/diagnostics": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Diagnostics */
        get: operations["getAttemptDiagnostics"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Runs */
        get: operations["listRuns"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** Ack */
        Ack: {
            /** Expected Revision */
            expected_revision: number;
            /** Reason */
            reason: string;
            /** Check No */
            check_no: number;
        };
        /** Action */
        Action: {
            /** Name */
            name: string;
            /** Enabled */
            enabled: boolean;
            /** Reason Code */
            reason_code: string | null;
            /** Message */
            message: string;
        };
        /** Attempt */
        Attempt: {
            /**
             * Attempt Id
             * Format: uuid
             */
            attempt_id: string;
            /** Attempt No */
            attempt_no: number;
            /** Reason */
            reason: string | null;
        } & {
            [key: string]: unknown;
        };
        /** Body_createFixingImport */
        Body_createFixingImport: {
            /** File */
            file: string;
            /**
             * Ref Id
             * Format: uuid
             */
            ref_id: string;
        };
        /** Body_createImport */
        Body_createImport: {
            /** File */
            file: string;
            /**
             * Market Date
             * Format: date
             */
            market_date: string;
            /**
             * Build Setting Id
             * Format: uuid
             */
            build_setting_id: string;
        };
        /** BondPrice */
        BondPrice: {
            /**
             * Settlement Date
             * Format: date
             */
            settlement_date: string;
            /** Clean */
            clean: number;
            /** Dirty */
            dirty: number;
            /** Accrued */
            accrued: number;
            /**
             * Unit
             * @constant
             */
            unit: "PER_100";
        };
        /** BuildInput */
        BuildInput: {
            /** Expected Revision */
            expected_revision: number;
            /** Component Keys */
            component_keys: ("JPY_DISCOUNT" | "ISSUER_Z" | "SYN_ON_FORECAST" | "SYN_TERM_3M_FORECAST")[];
        };
        /** BuildPreview */
        BuildPreview: {
            /**
             * Purpose
             * @constant
             */
            purpose: "BUILD";
            /**
             * Market Id
             * Format: uuid
             */
            market_id: string;
            /**
             * Fixing Cutoff
             * Format: date-time
             */
            fixing_cutoff: string;
        };
        /** BuiltComponent */
        BuiltComponent: {
            /** Component Key */
            component_key: string;
            /**
             * State
             * @constant
             */
            state: "BUILT";
            /**
             * Artifact Id
             * Format: uuid
             */
            artifact_id: string;
            /**
             * Build Attempt Id
             * Format: uuid
             */
            build_attempt_id: string;
            /**
             * Build Logic Id
             * Format: uuid
             */
            build_logic_id: string;
            /**
             * Fixing Set Id
             * Format: uuid
             */
            fixing_set_id: string;
            /** Fixing Count */
            fixing_count: number;
            /** Parent Artifact Id */
            parent_artifact_id: string | null;
            /** Annual Spread */
            annual_spread: string | null;
            /** Nodes */
            nodes: (components["schemas"]["DiscountNode"] | components["schemas"]["CreditNode"])[];
            /** Inputs */
            inputs: components["schemas"]["QuoteInput"][];
        } & {
            [key: string]: unknown;
        };
        /** Cancel */
        Cancel: {
            /** Reason */
            reason: string;
        };
        /** Candidate */
        Candidate: {
            /**
             * Import Id
             * Format: uuid
             */
            import_id: string;
            /** Row No */
            row_no: number;
            /**
             * Ref Id
             * Format: uuid
             */
            ref_id: string;
            /** Raw Line */
            raw_line: string;
            /** Index Id */
            index_id: string | null;
            /** Tenor */
            tenor: string | null;
            /** Observation Date */
            observation_date: string | null;
            /** Raw Value */
            raw_value: string | null;
            /** Raw Unit */
            raw_unit: string | null;
            /** Normalized Value */
            normalized_value: string | null;
            /** Published At */
            published_at: string | null;
            /** Source */
            source: string | null;
            /** Issues */
            issues: components["schemas"]["RowDiagnostic"][];
            /** Current Version Id */
            current_version_id: string | null;
            /** Occupying Version Id */
            occupying_version_id: string | null;
            /** Selectable */
            selectable: boolean;
        };
        /** CandidateId */
        CandidateId: {
            /**
             * Import Id
             * Format: uuid
             */
            import_id: string;
            /** Row No */
            row_no: number;
        };
        /** CandidatePage */
        CandidatePage: {
            /** Items */
            items: components["schemas"]["Candidate"][];
            /** Page */
            page: number;
            /** Page Size */
            page_size: number;
            /** Total */
            total: number;
        };
        /** Cashflow */
        Cashflow: {
            /** Period */
            period: number | null;
            /** Leg */
            leg?: string | null;
            /** Period No */
            period_no?: number | null;
            /** Observations */
            observations?: components["schemas"]["PricedObservation"][];
            /** Event Key */
            event_key: string;
            /** Payment No */
            payment_no: number;
            /**
             * Payment Date
             * Format: date
             */
            payment_date: string;
            /** Ccy */
            ccy: string;
            /** Amount */
            amount: number;
            /**
             * Discount Artifact Id
             * Format: uuid
             */
            discount_artifact_id: string;
            /** Discount Factor */
            discount_factor: number;
            /** Discounted Amount */
            discounted_amount: number;
        };
        /** Change */
        Change: {
            /** Expected Revision */
            expected_revision: number;
            /** Reason */
            reason: string;
        };
        /** Commit */
        Commit: {
            /**
             * Draft Token
             * Format: uuid
             */
            draft_token: string;
            /**
             * Reason
             * @description 初回確定時は任意。変更版の確定時は必須。
             */
            reason?: string;
        };
        /** Confirmation */
        Confirmation: {
            /**
             * Draft Token
             * Format: uuid
             */
            draft_token: string;
            /** Expected Current Version Id */
            expected_current_version_id: string | null;
            /**
             * Reason
             * @default
             */
            reason: string;
        };
        /** Conflict */
        Conflict: {
            /** Current State */
            current_state: string;
            /** Current Version Id */
            current_version_id?: string | null;
            /** Conflicting Version Id */
            conflicting_version_id?: string | null;
            /** Current Revision */
            current_revision?: number | null;
            /** Current Draft Token */
            current_draft_token?: string | null;
        };
        /** ContextDetail */
        ContextDetail: {
            /**
             * Fixing Cutoff
             * Format: date-time
             */
            fixing_cutoff: string;
            /**
             * Market Fixing Set Id
             * Format: uuid
             */
            market_fixing_set_id: string;
            /**
             * Market Fixing Cutoff
             * Format: date-time
             */
            market_fixing_cutoff: string;
            /**
             * Context Id
             * Format: uuid
             */
            context_id: string;
            /**
             * Trade Set Id
             * Format: uuid
             */
            trade_set_id: string;
            /** Members */
            members: components["schemas"]["ContextMember"][];
            /**
             * Valuation Date
             * Format: date
             */
            valuation_date: string;
            /**
             * Ref Id
             * Format: uuid
             */
            ref_id: string;
            /**
             * Market Id
             * Format: uuid
             */
            market_id: string;
            /**
             * Market Cutoff
             * Format: date-time
             */
            market_cutoff: string;
            /**
             * Pricing Setting Id
             * Format: uuid
             */
            pricing_setting_id: string;
            /**
             * Execution Setting Id
             * Format: uuid
             */
            execution_setting_id: string;
            /**
             * Build Setting Id
             * Format: uuid
             */
            build_setting_id: string;
            /**
             * Fixing Set Id
             * Format: uuid
             */
            fixing_set_id: string;
            /** Fixing Count */
            fixing_count: number;
            /**
             * Eval Logic Id
             * Format: uuid
             */
            eval_logic_id: string;
            /** Report Ccy */
            report_ccy: string | null;
            /** Requested */
            requested: {
                [key: string]: unknown;
            };
            /** Submitted Job Id */
            submitted_job_id: string | null;
        } & {
            [key: string]: unknown;
        };
        /** ContextMember */
        ContextMember: {
            /**
             * Trade Id
             * Format: uuid
             */
            trade_id: string;
            /**
             * Trade Version Id
             * Format: uuid
             */
            trade_version_id: string;
            /** Collateral Ccy */
            collateral_ccy: string;
        };
        /** ContextPreview */
        ContextPreview: {
            /**
             * Purpose
             * @constant
             */
            purpose: "CONTEXT";
            /**
             * Context Id
             * Format: uuid
             */
            context_id: string;
        };
        /** ContractObservation */
        ContractObservation: {
            /** Index Id */
            index_id: string;
            /**
             * Tenor
             * @enum {string}
             */
            tenor: "ON" | "3M";
            /**
             * Observation Date
             * Format: date
             */
            observation_date: string;
            /**
             * Next Business Date
             * Format: date
             */
            next_business_date: string;
            /** Index Value Date */
            index_value_date: string | null;
            /** Index Maturity Date */
            index_maturity_date: string | null;
            /**
             * Applied From
             * Format: date
             */
            applied_from: string;
            /**
             * Applied To
             * Format: date
             */
            applied_to: string;
            /**
             * Due At
             * Format: date-time
             */
            due_at: string;
        } & {
            [key: string]: unknown;
        };
        /** ContractPayment */
        ContractPayment: {
            /** Event Key */
            event_key: string;
            /** Payment No */
            payment_no: number;
            /**
             * Payment Date
             * Format: date
             */
            payment_date: string;
            /** Amount */
            amount: string | null;
            /** Observations */
            observations?: components["schemas"]["ContractObservation"][] | null;
        } & {
            [key: string]: unknown;
        };
        /** Coverage */
        Coverage: {
            /** Success */
            success: number;
            /** Failed */
            failed: number;
            /** Target */
            target: number;
            /**
             * Unit
             * @constant
             */
            unit: "TRADE";
        };
        /** CreditNode */
        CreditNode: {
            /**
             * Node Date
             * Format: date
             */
            node_date: string;
            /** Adjusted Df */
            adjusted_df: number;
        };
        /** CsvDraft */
        CsvDraft: {
            /** Previous Version Id */
            previous_version_id: string | null;
            /**
             * Reason
             * @default
             */
            reason: string;
            /**
             * Import Id
             * Format: uuid
             */
            import_id: string;
            /** Row No */
            row_no: number;
        };
        /** DiscountNode */
        DiscountNode: {
            /**
             * Node Date
             * Format: date
             */
            node_date: string;
            /** Df */
            df: number;
        };
        /** DraftReceipt */
        DraftReceipt: {
            /**
             * Fixing Version Id
             * Format: uuid
             */
            fixing_version_id: string;
            /** Version No */
            version_no: number;
            /**
             * State
             * @constant
             */
            state: "DRAFT";
            /**
             * Draft Token
             * Format: uuid
             */
            draft_token: string;
        };
        /** EditTrade */
        EditTrade: {
            /** Side */
            side?: ("BUY" | "SELL") | null;
            /** Book Key */
            book_key?: string | null;
            /** Issuer Key */
            issuer_key?: string | null;
            /** Ref Id */
            ref_id?: string | null;
            /** Cf Ccy */
            cf_ccy?: string | null;
            /** Collateral Ccy */
            collateral_ccy?: string | null;
            /** Csa Id */
            csa_id?: string | null;
            /** Payment Rule */
            payment_rule?: string | null;
            /** Notional */
            notional?: number | string | null;
            /** Redemption Amount */
            redemption_amount?: number | string | null;
            /** Purchase Amount */
            purchase_amount?: number | string | null;
            /** Trade Date */
            trade_date?: string | null;
            /** Settlement Date */
            settlement_date?: string | null;
            /** Maturity Date */
            maturity_date?: string | null;
            /** Effective From */
            effective_from?: string | null;
            terms?: components["schemas"]["IrsInput"] | null;
            /**
             * Draft Token
             * Format: uuid
             */
            draft_token: string;
        };
        /** ErrorDetail */
        ErrorDetail: {
            /** Fixing Cutoff */
            fixing_cutoff?: string | null;
            /** Code */
            code: string;
            /** Message */
            message: string;
            /** Issues */
            issues: components["schemas"]["Issue"][];
            /** Job Id */
            job_id: string | null;
            /** Status */
            status: "REJECTED" | null;
            conflict?: components["schemas"]["Conflict"] | null;
        };
        /** Event */
        Event: {
            /** Event */
            event: string;
            /** Reason */
            reason: string;
            /**
             * Recorded At
             * Format: date-time
             */
            recorded_at: string;
        };
        /** FixedLeg */
        FixedLeg: {
            /** Direction */
            direction?: string | null;
            /** Rate */
            rate?: string | null;
            schedule?: components["schemas"]["ScheduleInput"] | null;
        } & {
            [key: string]: unknown;
        };
        /** FixingDetail */
        FixingDetail: {
            /**
             * Fixing Version Id
             * Format: uuid
             */
            fixing_version_id: string;
            /** Version No */
            version_no: number;
            /** Previous Version Id */
            previous_version_id: string | null;
            /**
             * State
             * @enum {string}
             */
            state: "DRAFT" | "CONFIRMED" | "SUPERSEDED" | "DISCARDED";
            /**
             * Source Kind
             * @enum {string}
             */
            source_kind: "CSV" | "MANUAL";
            /** Import Id */
            import_id: string | null;
            /** Row No */
            row_no: number | null;
            /**
             * Recorded At
             * Format: date-time
             */
            recorded_at: string;
            /** Confirmed At */
            confirmed_at: string | null;
            /** Index Id */
            index_id: string;
            /** Tenor */
            tenor: string;
            /**
             * Observation Date
             * Format: date
             */
            observation_date: string;
            /**
             * Ref Id
             * Format: uuid
             */
            ref_id: string;
            /** Source */
            source: string;
            /** Raw Value */
            raw_value: string;
            /** Raw Unit */
            raw_unit: string;
            /** Normalized Value */
            normalized_value: string;
            /**
             * Published At
             * Format: date-time
             */
            published_at: string;
            /** Reason */
            reason: string;
            /** Discard Reason */
            discard_reason: string | null;
            /** Draft Token */
            draft_token: string | null;
            /** Current Version Id */
            current_version_id: string | null;
            /** Raw Line */
            raw_line: string | null;
            /** Version History */
            version_history: components["schemas"]["VersionEntry"][];
            /** History */
            history: components["schemas"]["Event"][];
            /** Fixing Set Ids */
            fixing_set_ids: string[];
            /** Actions */
            actions: components["schemas"]["Action"][];
        };
        /** FixingImport */
        FixingImport: {
            /**
             * Import Id
             * Format: uuid
             */
            import_id: string;
            /** Filename */
            filename: string;
            /**
             * Ref Id
             * Format: uuid
             */
            ref_id: string;
            /**
             * Status
             * @enum {string}
             */
            status: "QUEUED" | "RUNNING" | "SUCCEEDED" | "PARTIAL" | "FAILED";
            /** Attempt No */
            attempt_no: number;
            /** Reason */
            reason: string | null;
            /** Target Count */
            target_count: number;
            /** Success Count */
            success_count: number;
            /** Failed Count */
            failed_count: number;
            /** Confirmed Count */
            confirmed_count: number;
            /** Rows */
            rows: components["schemas"]["Candidate"][];
            /** Related Candidates */
            related_candidates: components["schemas"]["RelatedCandidates"][];
        };
        /** FixingPage */
        FixingPage: {
            /** Items */
            items: components["schemas"]["FixingVersion"][];
            /** Page */
            page: number;
            /** Page Size */
            page_size: number;
            /** Total */
            total: number;
        };
        /** FixingRequirement */
        FixingRequirement: {
            /** Index Id */
            index_id: string;
            /** Tenor */
            tenor: string;
            /**
             * Observation Date
             * Format: date
             */
            observation_date: string;
            /**
             * Due At
             * Format: date-time
             */
            due_at: string;
            /**
             * Status
             * @enum {string}
             */
            status: "ACTUAL" | "FORECAST" | "MISSING";
            /** Fixing Version Id */
            fixing_version_id: string | null;
            /** Later Confirmed Version Id */
            later_confirmed_version_id: string | null;
            /** Later Confirmed At */
            later_confirmed_at: string | null;
            /** Uses */
            uses: components["schemas"]["RequirementUse"][];
        };
        /** FixingRevision */
        FixingRevision: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * Fixing Cutoff
             * Format: date-time
             */
            fixing_cutoff: string;
            /**
             * Reason
             * @default
             */
            reason: string;
        };
        /** FixingRevisionEvent */
        FixingRevisionEvent: {
            /** Revision */
            revision: number;
            /**
             * Old Set Id
             * Format: uuid
             */
            old_set_id: string;
            /**
             * New Set Id
             * Format: uuid
             */
            new_set_id: string;
            /**
             * Old Cutoff
             * Format: date-time
             */
            old_cutoff: string;
            /**
             * New Cutoff
             * Format: date-time
             */
            new_cutoff: string;
            /** Reason */
            reason: string;
            /**
             * Recorded At
             * Format: date-time
             */
            recorded_at: string;
        };
        /** FixingVersion */
        FixingVersion: {
            /**
             * Fixing Version Id
             * Format: uuid
             */
            fixing_version_id: string;
            /** Version No */
            version_no: number;
            /** Previous Version Id */
            previous_version_id: string | null;
            /**
             * State
             * @enum {string}
             */
            state: "DRAFT" | "CONFIRMED" | "SUPERSEDED" | "DISCARDED";
            /**
             * Source Kind
             * @enum {string}
             */
            source_kind: "CSV" | "MANUAL";
            /** Import Id */
            import_id: string | null;
            /** Row No */
            row_no: number | null;
            /**
             * Recorded At
             * Format: date-time
             */
            recorded_at: string;
            /** Confirmed At */
            confirmed_at: string | null;
            /** Index Id */
            index_id: string;
            /** Tenor */
            tenor: string;
            /**
             * Observation Date
             * Format: date
             */
            observation_date: string;
            /**
             * Ref Id
             * Format: uuid
             */
            ref_id: string;
            /** Source */
            source: string;
            /** Raw Value */
            raw_value: string;
            /** Raw Unit */
            raw_unit: string;
            /** Normalized Value */
            normalized_value: string;
            /**
             * Published At
             * Format: date-time
             */
            published_at: string;
            /** Reason */
            reason: string;
            /** Discard Reason */
            discard_reason: string | null;
            /** Draft Token */
            draft_token: string | null;
        };
        /** FloatingLeg */
        FloatingLeg: {
            /** Direction */
            direction?: string | null;
            /** Index Id */
            index_id?: string | null;
            /** Tenor */
            tenor?: string | null;
            /** Spread */
            spread?: string | null;
            schedule?: components["schemas"]["ScheduleInput"] | null;
            /** Stub Rate Rule */
            stub_rate_rule?: string | null;
            /** Observation Shift */
            observation_shift?: number | null;
            /** Lookback */
            lookback?: number | null;
            /** Lockout */
            lockout?: number | null;
        } & {
            [key: string]: unknown;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** ImportReceipt */
        ImportReceipt: {
            /**
             * Import Id
             * Format: uuid
             */
            import_id: string;
            /**
             * Status
             * @constant
             */
            status: "QUEUED";
        };
        /** IrsInput */
        IrsInput: {
            fixed_leg?: components["schemas"]["FixedLeg"] | null;
            float_leg?: components["schemas"]["FloatingLeg"] | null;
        } & {
            [key: string]: unknown;
        };
        /** Issue */
        Issue: {
            fixing_requirement?: components["schemas"]["FixingRequirement"] | null;
            /** Code */
            code: string;
            /** Message */
            message: string;
            /** Field */
            field?: string | null;
            /** Raw Value */
            raw_value?: string | null;
            /** Severity */
            severity?: ("WARNING" | "ERROR") | null;
            /** Index Id */
            index_id?: string | null;
            /** Tenor */
            tenor?: string | null;
        };
        /** JobDetail */
        JobDetail: {
            /**
             * Job Id
             * Format: uuid
             */
            job_id: string;
            /**
             * Context Id
             * Format: uuid
             */
            context_id: string;
            /** Source Job Id */
            source_job_id: string | null;
            /**
             * Status
             * @enum {string}
             */
            status: "RECEIVED" | "VALIDATING" | "REJECTED" | "QUEUED" | "RUNNING" | "CANCEL_REQUESTED" | "CANCELLED" | "FAILED" | "COMPLETED_WITH_ERRORS" | "COMPLETED";
            /**
             * Market Id
             * Format: uuid
             */
            market_id: string;
            /** Stop Reason */
            stop_reason: string | null;
            /**
             * Logic Id
             * Format: uuid
             */
            logic_id: string;
            /** Reason */
            reason: string | null;
            /**
             * Requested At
             * Format: date-time
             */
            requested_at: string;
            progress: components["schemas"]["Progress"];
            coverage: components["schemas"]["Coverage"];
            /** Attempts */
            attempts: components["schemas"]["Attempt"][];
            /** Actions */
            actions: components["schemas"]["Action"][];
            /** History */
            history: components["schemas"]["Event"][];
        } & {
            [key: string]: unknown;
        };
        /** JobReceipt */
        JobReceipt: {
            /**
             * Job Id
             * Format: uuid
             */
            job_id: string;
            /**
             * Context Id
             * Format: uuid
             */
            context_id: string;
            /** Source Job Id */
            source_job_id: string | null;
            /**
             * Status
             * @enum {string}
             */
            status: "RECEIVED" | "VALIDATING" | "REJECTED" | "QUEUED" | "RUNNING" | "CANCEL_REQUESTED" | "CANCELLED" | "FAILED" | "COMPLETED_WITH_ERRORS" | "COMPLETED";
        };
        /** Lock */
        Lock: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * Qa Id
             * Format: uuid
             */
            qa_id: string;
            /** Reason */
            reason?: string;
        };
        /** LogicVersion */
        LogicVersion: {
            /**
             * Logic Id
             * Format: uuid
             */
            logic_id: string;
            /** Version */
            version: string;
            /** Git Sha */
            git_sha: string;
            /** Dirty */
            dirty: boolean;
            /** Artifact Sha256 */
            artifact_sha256: string;
            /** Lock Sha256 */
            lock_sha256: string;
        };
        /** ManualDraft */
        ManualDraft: {
            /** Previous Version Id */
            previous_version_id: string | null;
            /**
             * Reason
             * @default
             */
            reason: string;
            /**
             * Ref Id
             * Format: uuid
             */
            ref_id: string;
            /** Index Id */
            index_id: string;
            /** Tenor */
            tenor: string;
            /**
             * Observation Date
             * Format: date
             */
            observation_date: string;
            /** Value */
            value: string;
            /** Unit */
            unit: string;
            /**
             * Published At
             * Format: date-time
             */
            published_at: string;
            /** Source */
            source: string;
        };
        /** MarketDetail */
        MarketDetail: {
            /** Fixing Revisions */
            fixing_revisions: components["schemas"]["FixingRevisionEvent"][];
            /**
             * Fixing Set Id
             * Format: uuid
             */
            fixing_set_id: string;
            /**
             * Fixing Cutoff
             * Format: date-time
             */
            fixing_cutoff: string;
            /** Refresh Required Components */
            refresh_required_components: string[];
            fixing_counts: components["schemas"]["RequirementCounts"];
            /** Missing Fixings */
            missing_fixings: components["schemas"]["FixingRequirement"][];
            /**
             * Market Id
             * Format: uuid
             */
            market_id: string;
            /**
             * State
             * @enum {string}
             */
            state: "DRAFT" | "BUILDING" | "BUILD_FAILED" | "QA_PENDING" | "QA_FAILED" | "LOCKED" | "DISCARDED";
            /**
             * Market Date
             * Format: date
             */
            market_date: string;
            /** Scope */
            scope: string;
            /** Revision */
            revision: number;
            /**
             * Observation Cutoff
             * Format: date-time
             */
            observation_cutoff: string;
            /**
             * Ref Id
             * Format: uuid
             */
            ref_id: string;
            /**
             * Build Setting Id
             * Format: uuid
             */
            build_setting_id: string;
            /** Qa Id */
            qa_id: string | null;
            /** Locked At */
            locked_at: string | null;
            /** Stopped At */
            stopped_at: string | null;
            /** Stop Reason */
            stop_reason: string | null;
            /** Successor Market Id */
            successor_market_id: string | null;
            /** Components */
            components: (components["schemas"]["MissingComponent"] | components["schemas"]["BuiltComponent"])[];
            /** Quotes */
            quotes: components["schemas"]["QuoteInput"][];
            /** Build Attempts */
            build_attempts: {
                [key: string]: unknown;
            }[];
            /** Qa Runs */
            qa_runs: {
                [key: string]: unknown;
            }[];
            /** Actions */
            actions: components["schemas"]["Action"][];
            /** History */
            history: components["schemas"]["Event"][];
            /** Job Ids */
            job_ids: string[];
        } & {
            [key: string]: unknown;
        };
        /** MarketSelection */
        MarketSelection: {
            /**
             * Mode
             * @enum {string}
             */
            mode: "LATEST" | "EXPLICIT";
            /** Scope */
            scope?: string | null;
            /** Market Id */
            market_id?: string | null;
        };
        /** MissingComponent */
        MissingComponent: {
            /** Component Key */
            component_key: string;
            /**
             * State
             * @constant
             */
            state: "MISSING";
            /** Artifact Id */
            artifact_id: null;
        };
        /** NewIrs */
        NewIrs: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            product: "IRS";
            /** Trade Date */
            trade_date?: string | null;
            /** Effective From */
            effective_from?: string | null;
            /** Ref Id */
            ref_id?: string | null;
            /** Book Key */
            book_key?: string | null;
            /** Cf Ccy */
            cf_ccy?: string | null;
            /** Collateral Ccy */
            collateral_ccy?: string | null;
            /** Notional */
            notional?: number | string | null;
            terms?: components["schemas"]["IrsInput"];
        };
        /** NewMarket */
        NewMarket: {
            /**
             * Market Date
             * Format: date
             */
            market_date: string;
            /** Scope */
            scope: string;
            /**
             * Observation Cutoff
             * Format: date-time
             */
            observation_cutoff: string;
            /**
             * Fixing Cutoff
             * Format: date-time
             */
            fixing_cutoff: string;
            /**
             * Build Setting Id
             * Format: uuid
             */
            build_setting_id: string;
            /**
             * Ref Id
             * Format: uuid
             */
            ref_id: string;
            /** Decision Ids */
            decision_ids: string[];
            /** Reason */
            reason?: string;
        };
        /** NewTrade */
        NewTrade: {
            /** Side */
            side?: ("BUY" | "SELL") | null;
            /** Book Key */
            book_key?: string | null;
            /** Issuer Key */
            issuer_key?: string | null;
            /** Ref Id */
            ref_id?: string | null;
            /** Cf Ccy */
            cf_ccy?: string | null;
            /** Collateral Ccy */
            collateral_ccy?: string | null;
            /** Csa Id */
            csa_id?: string | null;
            /** Payment Rule */
            payment_rule?: string | null;
            /** Notional */
            notional?: number | string | null;
            /** Redemption Amount */
            redemption_amount?: number | string | null;
            /** Purchase Amount */
            purchase_amount?: number | string | null;
            /** Trade Date */
            trade_date?: string | null;
            /** Settlement Date */
            settlement_date?: string | null;
            /** Maturity Date */
            maturity_date?: string | null;
            /** Effective From */
            effective_from?: string | null;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            product: "DISCOUNT_BOND";
        };
        /** PricedObservation */
        PricedObservation: {
            /** Index Id */
            index_id: string;
            /** Tenor */
            tenor: string;
            /**
             * Observation Date
             * Format: date
             */
            observation_date: string;
            /**
             * Next Business Date
             * Format: date
             */
            next_business_date: string;
            /** Index Value Date */
            index_value_date: string | null;
            /** Index Maturity Date */
            index_maturity_date: string | null;
            /** Forecast From Date */
            forecast_from_date: string | null;
            /** Forecast To Date */
            forecast_to_date: string | null;
            /**
             * From Date
             * Format: date
             */
            from_date: string;
            /**
             * To Date
             * Format: date
             */
            to_date: string;
            /**
             * Due At
             * Format: date-time
             */
            due_at: string;
            /** Days */
            days: number;
            /** Rate */
            rate: number;
            /**
             * Status
             * @enum {string}
             */
            status: "ACTUAL" | "FORECAST";
            /** Fixing Version Id */
            fixing_version_id: string | null;
            /** Forecast Artifact Id */
            forecast_artifact_id: string | null;
            /** Build Attempt Id */
            build_attempt_id: string | null;
        };
        /** Progress */
        Progress: {
            /** Completed */
            completed: number;
            /** Target */
            target: number;
        };
        /** PvInput */
        PvInput: {
            /**
             * Valuation Date
             * Format: date
             */
            valuation_date: string;
            /** Trade Ids */
            trade_ids: string[];
            /**
             * Trade As Of
             * Format: date-time
             */
            trade_as_of: string;
            /**
             * Trade Record Cutoff
             * Format: date-time
             */
            trade_record_cutoff: string;
            market: components["schemas"]["MarketSelection"];
            /**
             * Market Cutoff
             * Format: date-time
             */
            market_cutoff: string;
            /**
             * Fixing Cutoff
             * Format: date-time
             */
            fixing_cutoff: string;
            /**
             * Ref As Of
             * Format: date-time
             */
            ref_as_of: string;
            /** Ref Id */
            ref_id?: string | null;
            /**
             * Pricing Setting Id
             * Format: uuid
             */
            pricing_setting_id: string;
            /**
             * Execution Setting Id
             * Format: uuid
             */
            execution_setting_id: string;
            /** Report Ccy */
            report_ccy?: string | null;
        };
        /** PvPreview */
        PvPreview: {
            /**
             * Purpose
             * @constant
             */
            purpose: "PV";
            conditions: components["schemas"]["PvInput"];
        };
        /** PvResults */
        PvResults: {
            /**
             * Kind
             * @enum {string}
             */
            kind: "OFFICIAL" | "UNIT_ERRORS" | "NO_RESULT";
            /**
             * Job Id
             * Format: uuid
             */
            job_id: string;
            /**
             * Context Id
             * Format: uuid
             */
            context_id: string;
            coverage: components["schemas"]["Coverage"];
            /** Reason */
            reason: string | null;
            /** Report Ccy */
            report_ccy: string | null;
            /** Totals By Ccy */
            totals_by_ccy: {
                [key: string]: number;
            };
            /** Report Total */
            report_total: number | null;
            /** Items */
            items: components["schemas"]["PvUnit"][];
        };
        /** PvUnit */
        PvUnit: {
            /**
             * Trade Id
             * Format: uuid
             */
            trade_id: string;
            /**
             * Trade Version Id
             * Format: uuid
             */
            trade_version_id: string;
            /** Result Ccy */
            result_ccy: string;
            /** Collateral Ccy */
            collateral_ccy: string;
            /** Pv */
            pv: number | null;
            /**
             * Status
             * @enum {string}
             */
            status: "SUCCESS" | "FAILED";
            /** Diagnostic Code */
            diagnostic_code: string | null;
            /** Model */
            model: string;
            bond_price: components["schemas"]["BondPrice"] | null;
            /** Cashflows */
            cashflows: components["schemas"]["Cashflow"][];
            /** Clean */
            clean: number | null;
            /** Dirty */
            dirty: number | null;
            /** Accrued */
            accrued: number | null;
            /** Settlement Date */
            settlement_date: string | null;
        };
        /** QuoteDecision */
        QuoteDecision: {
            /**
             * Decision
             * @enum {string}
             */
            decision: "ADOPT" | "EXCLUDE";
            /**
             * Reason
             * @description 初回採用時は任意。除外・既存判断の更新時は必須。
             */
            reason?: string;
            /** Previous Decision Id */
            previous_decision_id?: string | null;
        };
        /** QuoteInput */
        QuoteInput: {
            /** Quote Key */
            quote_key: string;
            /**
             * Quote Version Id
             * Format: uuid
             */
            quote_version_id: string;
            /**
             * Import Id
             * Format: uuid
             */
            import_id: string;
            /** Row No */
            row_no: number;
            /** Raw Value */
            raw_value: string;
            /** Raw Unit */
            raw_unit: string;
            /** Raw Line */
            raw_line: string;
            /** Normalized Value */
            normalized_value: string;
        } & {
            [key: string]: unknown;
        };
        /** RefInput */
        RefInput: {
            /**
             * Set Key
             * @default STANDARD
             */
            set_key: string;
            /** Version No */
            version_no: number;
            /**
             * Valid From
             * Format: date-time
             */
            valid_from: string;
            /** Valid To */
            valid_to?: string | null;
            /** Rules */
            rules: {
                [key: string]: unknown;
            };
            /** Reason */
            reason: string;
        };
        /** ReferenceDetail */
        ReferenceDetail: {
            /**
             * Ref Id
             * Format: uuid
             */
            ref_id: string;
            /** Set Key */
            set_key: string;
            /** Version No */
            version_no: number;
            /** State */
            state: string;
            /** Rules */
            rules: {
                [key: string]: unknown;
            };
            /** Scopes */
            scopes: components["schemas"]["ReferenceScope"][];
        } & {
            [key: string]: unknown;
        };
        /** ReferencePage */
        ReferencePage: {
            /** Items */
            items: components["schemas"]["ReferenceVersion"][];
            /** Page */
            page: number;
            /** Page Size */
            page_size: number;
            /** Total */
            total: number;
        };
        /** ReferenceScope */
        ReferenceScope: {
            /** Scope */
            scope: string;
        };
        /** ReferenceVersion */
        ReferenceVersion: {
            /**
             * Ref Id
             * Format: uuid
             */
            ref_id: string;
            /** Set Key */
            set_key: string;
            /** Version No */
            version_no: number;
            /** State */
            state: string;
            /** Rules */
            rules: {
                [key: string]: unknown;
            };
        } & {
            [key: string]: unknown;
        };
        /** RelatedCandidates */
        RelatedCandidates: {
            /** Index Id */
            index_id: string;
            /** Tenor */
            tenor: string;
            /**
             * Observation Date
             * Format: date
             */
            observation_date: string;
            /** Candidates */
            candidates: components["schemas"]["CandidateId"][];
        };
        /** Replacement */
        Replacement: {
            /** Expected Revision */
            expected_revision: number;
            /** Reason */
            reason: string;
            /** Replace Decision Ids */
            replace_decision_ids: string[];
            /**
             * Remove Quote Keys
             * @default []
             */
            remove_quote_keys: string[];
        };
        /** RequirementCounts */
        RequirementCounts: {
            /** Required Keys */
            required_keys: number;
            /** Actual Keys */
            actual_keys: number;
            /** Forecast Keys */
            forecast_keys: number;
            /** Missing Keys */
            missing_keys: number;
        };
        /** RequirementReport */
        RequirementReport: {
            /** Required Keys */
            required_keys: number;
            /** Actual Keys */
            actual_keys: number;
            /** Forecast Keys */
            forecast_keys: number;
            /** Missing Keys */
            missing_keys: number;
            /**
             * Fixing Cutoff
             * Format: date-time
             */
            fixing_cutoff: string;
            /** Affected Trades */
            affected_trades: number;
            /** Items */
            items: components["schemas"]["FixingRequirement"][];
        };
        /** RequirementUse */
        RequirementUse: {
            /** Trade Version Id */
            trade_version_id?: string | null;
            /** Leg */
            leg?: string | null;
            /** Period */
            period?: number | null;
            /** Component Key */
            component_key?: string | null;
            /**
             * Purpose
             * @enum {string}
             */
            purpose: "BUILD" | "COUPON";
            /** Index Value Date */
            index_value_date?: string | null;
            /** Index Maturity Date */
            index_maturity_date?: string | null;
            /**
             * From Date
             * Format: date
             */
            from_date: string;
            /**
             * To Date
             * Format: date
             */
            to_date: string;
            /** Days */
            days: number;
        };
        /** Revision */
        Revision: {
            /** Expected Revision */
            expected_revision: number;
        };
        /** RowDiagnostic */
        RowDiagnostic: {
            /**
             * Severity
             * @enum {string}
             */
            severity: "WARNING" | "ERROR";
            /** Code */
            code: string;
            /** Field */
            field: string;
            /** Message */
            message: string;
            /** Raw Value */
            raw_value: string | null;
        };
        /** ScenarioPreview */
        ScenarioPreview: {
            /**
             * Purpose
             * @constant
             */
            purpose: "WHAT_IF";
            /**
             * Source Context Id
             * Format: uuid
             */
            source_context_id: string;
            /**
             * Valuation Date
             * Format: date
             */
            valuation_date: string;
        };
        /** ScheduleInput */
        ScheduleInput: {
            /** Start */
            start?: string | null;
            /** End */
            end?: string | null;
            /** Frequency */
            frequency?: string | null;
            /** Rule Key */
            rule_key?: string | null;
            /** Roll Day */
            roll_day?: number | string | null;
            /** Stub */
            stub?: string | null;
            /** Payment Lag Business Days */
            payment_lag_business_days?: number | null;
        } & {
            [key: string]: unknown;
        };
        /** SettingInput */
        SettingInput: {
            /**
             * Kind
             * @enum {string}
             */
            kind: "BUILD" | "PRICING" | "EXECUTION";
            /** Setting Key */
            setting_key: string;
            /** Version No */
            version_no: number;
            /**
             * Ref Id
             * Format: uuid
             */
            ref_id: string;
            /** Rules */
            rules: {
                [key: string]: unknown;
            };
            /** Reason */
            reason: string;
        };
        /** Stop */
        Stop: {
            /** Expected Revision */
            expected_revision: number;
            /** Reason */
            reason: string;
            /** Successor Market Id */
            successor_market_id?: string | null;
        };
        /** Submit */
        Submit: {
            /**
             * Context Id
             * Format: uuid
             */
            context_id: string;
        };
        /** TradeVersion */
        TradeVersion: {
            /**
             * Product
             * @enum {string}
             */
            product: "DISCOUNT_BOND" | "IRS";
            /**
             * Trade Id
             * Format: uuid
             */
            trade_id: string;
            /**
             * Trade Version Id
             * Format: uuid
             */
            trade_version_id: string;
            /**
             * Version State
             * @enum {string}
             */
            version_state: "DRAFT" | "COMMITTED" | "SUPERSEDED" | "DISCARDED";
            /** Contract State */
            contract_state: ("ACTIVE" | "CANCELLED") | null;
            /** Ref Id */
            ref_id: string | null;
            /** Committed At */
            committed_at: string | null;
            /**
             * Draft Token
             * Format: uuid
             */
            draft_token: string;
            /** Payments */
            payments: components["schemas"]["ContractPayment"][];
            /** History */
            history: components["schemas"]["Event"][];
            /** Job Ids */
            job_ids: string[];
        } & {
            [key: string]: unknown;
        };
        /** TransitionReceipt */
        TransitionReceipt: {
            /**
             * Fixing Version Id
             * Format: uuid
             */
            fixing_version_id: string;
            /**
             * State
             * @enum {string}
             */
            state: "CONFIRMED" | "DISCARDED";
            /**
             * Server Time
             * Format: date-time
             */
            server_time: string;
        };
        /** ValidationError */
        ValidationError: {
            /** Location */
            loc: (string | number)[];
            /** Message */
            msg: string;
            /** Error Type */
            type: string;
            /** Input */
            input?: unknown;
            /** Context */
            ctx?: Record<string, never>;
        };
        /** VersionEntry */
        VersionEntry: {
            /**
             * Fixing Version Id
             * Format: uuid
             */
            fixing_version_id: string;
            /** Version No */
            version_no: number;
            /** Previous Version Id */
            previous_version_id: string | null;
            /**
             * State
             * @enum {string}
             */
            state: "DRAFT" | "CONFIRMED" | "SUPERSEDED" | "DISCARDED";
            /**
             * Source Kind
             * @enum {string}
             */
            source_kind: "CSV" | "MANUAL";
            /** Import Id */
            import_id: string | null;
            /** Row No */
            row_no: number | null;
            /**
             * Recorded At
             * Format: date-time
             */
            recorded_at: string;
            /** Confirmed At */
            confirmed_at: string | null;
        };
        /** Discard */
        pyquant__fixing_contracts__Discard: {
            /**
             * Draft Token
             * Format: uuid
             */
            draft_token: string;
            /** Reason */
            reason: string;
        };
        /** Discard */
        pyquant__trades__Discard: {
            /**
             * Draft Token
             * Format: uuid
             */
            draft_token: string;
            /** Reason */
            reason: string;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    getApiVersion: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
        };
    };
    listRefSets: {
        parameters: {
            query?: {
                ref_as_of?: string | null;
                set_key?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReferencePage"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    createRefSet: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RefInput"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    getRefSet: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                ref_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReferenceDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    validateRefSet: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                ref_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    publishRefSet: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                ref_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    listSettings: {
        parameters: {
            query?: {
                kind?: string | null;
                state?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    createSetting: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SettingInput"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    getSetting: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                setting_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    publishSetting: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                setting_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    getFixingSet: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                fixing_set_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    getLogicVersion: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                logic_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["LogicVersion"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    listTrades: {
        parameters: {
            query?: {
                book_key?: string | null;
                product?: string | null;
                cf_ccy?: string | null;
                version_state?: string | null;
                business_at?: string | null;
                record_cutoff?: string | null;
                contract_state?: string | null;
                sort?: string;
                page_size?: number;
                page_number?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    createTrade: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["NewTrade"] | components["schemas"]["NewIrs"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TradeVersion"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    getTradeVersion: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                trade_id: string;
                version_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TradeVersion"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    updateTradeDraft: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                trade_id: string;
                version_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["EditTrade"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TradeVersion"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    previewTrade: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                trade_id: string;
                version_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TradeVersion"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    commitTrade: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                trade_id: string;
                version_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Commit"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TradeVersion"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    discardTrade: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                trade_id: string;
                version_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["pyquant__trades__Discard"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TradeVersion"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    createImport: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_createImport"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    getImport: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                import_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    decideQuote: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                quote_version_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["QuoteDecision"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    listQuotes: {
        parameters: {
            query: {
                market_date: string;
                decision: "ADOPT";
                quote_key?: string | null;
                observation_cutoff?: string | null;
                page_number?: number;
                page_size?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    createFixingImport: {
        parameters: {
            query?: never;
            header: {
                "X-Operation-Id": string;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_createFixingImport"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImportReceipt"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Unprocessable Entity */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
        };
    };
    getFixingImport: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                import_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["FixingImport"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Unprocessable Entity */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
        };
    };
    listFixingCandidates: {
        parameters: {
            query?: {
                index_id?: string | null;
                tenor?: string | null;
                observation_date_from?: string | null;
                observation_date_to?: string | null;
                import_id?: string | null;
                selected?: boolean | null;
                page_number?: number;
                page_size?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CandidatePage"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Unprocessable Entity */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
        };
    };
    createFixingDraft: {
        parameters: {
            query?: never;
            header: {
                "X-Operation-Id": string;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CsvDraft"] | components["schemas"]["ManualDraft"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DraftReceipt"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Unprocessable Entity */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
        };
    };
    confirmFixing: {
        parameters: {
            query?: never;
            header: {
                "X-Operation-Id": string;
            };
            path: {
                version_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Confirmation"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TransitionReceipt"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Unprocessable Entity */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
        };
    };
    discardFixing: {
        parameters: {
            query?: never;
            header: {
                "X-Operation-Id": string;
            };
            path: {
                version_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["pyquant__fixing_contracts__Discard"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TransitionReceipt"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Unprocessable Entity */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
        };
    };
    listFixings: {
        parameters: {
            query?: {
                index_id?: string | null;
                tenor?: string | null;
                observation_date_from?: string | null;
                observation_date_to?: string | null;
                state?: ("DRAFT" | "CONFIRMED" | "SUPERSEDED" | "DISCARDED") | null;
                as_of?: string | null;
                page_number?: number;
                page_size?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["FixingPage"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Unprocessable Entity */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
        };
    };
    getFixingVersion: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                version_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["FixingDetail"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Unprocessable Entity */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
        };
    };
    listMarkets: {
        parameters: {
            query?: {
                market_id?: string | null;
                market_date?: string | null;
                state?: string | null;
                usable?: boolean | null;
                sort?: string;
                page_number?: number;
                page_size?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    createMarket: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["NewMarket"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MarketDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    getMarket: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                market_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MarketDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    replaceMarketQuotes: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                market_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Replacement"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MarketDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    resolveBuildFixings: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                market_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["FixingRevision"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MarketDetail"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Unprocessable Entity */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
        };
    };
    startBuild: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                market_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["BuildInput"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Unprocessable Entity */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
        };
    };
    getBuild: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                build_attempt_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    runMarketQa: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                market_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Revision"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    ackWarning: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                market_id: string;
                qa_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Ack"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    lockMarket: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                market_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Lock"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MarketDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    returnMarketDraft: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                market_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Change"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MarketDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    discardMarket: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                market_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Change"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MarketDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    cloneMarket: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                market_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Change"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MarketDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    stopMarket: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                market_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Stop"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MarketDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    previewFixingRequirements: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PvPreview"] | components["schemas"]["BuildPreview"] | components["schemas"]["ContextPreview"] | components["schemas"]["ScenarioPreview"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RequirementReport"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Unprocessable Entity */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
        };
    };
    confirmPv: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PvInput"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ContextDetail"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Unprocessable Entity */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
        };
    };
    getContext: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                context_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ContextDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    startPv: {
        parameters: {
            query?: never;
            header: {
                "Idempotency-Key": string;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Submit"];
            };
        };
        responses: {
            /** @description OK */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["JobReceipt"];
                };
            };
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["JobReceipt"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Unprocessable Entity */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
        };
    };
    replayJob: {
        parameters: {
            query?: never;
            header: {
                "Idempotency-Key": string;
            };
            path: {
                source_job_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description OK */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["JobReceipt"];
                };
            };
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["JobReceipt"];
                };
            };
            /** @description Bad Request */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
            /** @description Unprocessable Entity */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorDetail"];
                };
            };
        };
    };
    getJob: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["JobDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    cancelJob: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Cancel"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["JobDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    getPvResults: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PvResults"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    getAttemptDiagnostics: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: string;
                attempt_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    listRuns: {
        parameters: {
            query?: {
                kind?: string | null;
                display_state?: string | null;
                market_id?: string | null;
                trade_id?: string | null;
                book_key?: string | null;
                valuation_date?: string | null;
                requested_date?: string | null;
                has_issues?: boolean | null;
                page_number?: number;
                page_size?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
}
