// bridge.cpp -- lets YouBeware ask NOMGR whether a payment may clear.
//
// This links NOMGR's own sources and calls its check_trade(). No NOMGR rule is
// reimplemented here. If NOMGR's trade check changes, rebuild and YouBeware
// follows it.
//
// One payment per run, whitespace-separated on stdin:
//
//   offer <offer_id> <gives_gold_milligram_value>
//   vault <milligrams>                gold physically held for all accounts
//   account <milligrams>              the payer's own balance
//   participant <id> <0|1>            a party; 1 = natural person
//   offering <participant_id>         the payer
//   require <participant_id>          a payee
//   ban <participant_id> <banned_id>  a boycott
//   end
//
// One line on stdout:  clear | refused structural | refused vault <short_mg> |
//                      refused account <short_mg>
// Anything malformed exits 2 with nothing on stdout, which the caller must
// treat as "do not pay".
//
// WHY THE ACCOUNT IS CHECKED SEPARATELY
//
// check_trade() compares an offer with the whole vault. It never reads
// Account::gold_milligram_balance, so a payer with an empty account would
// clear as long as anyone else had gold on deposit. The same NOMGR resource
// check is therefore run a second time against the payer's account alone.

#include "NOMGR.hpp"
#include "triggerable.hpp"

#include <cstdio>
#include <iostream>
#include <map>
#include <string>

// Defined in NOMGR.cpp but not declared in a public header.
Trade_Check* create_trade_check(Market* market, Vault* vault, __int64 offer_id);

static int malformed(const char* why) {
    std::fprintf(stderr, "nomgr_bridge: %s\n", why);
    return 2;
}

static void empty_list(__int64*& v, __int64& top, __int64& cap) {
    v = simp_vector_create(16);
    top = -1;
    cap = 16;
}

int main() {
    Market* market = create_market();
    std::map<__int64, Participant*> parties;

    Offer* offer = new Offer();
    empty_list(offer->participants_offering, offer->participants_offering_vtop, offer->participants_offering_vcap);
    empty_list(offer->participants_require, offer->participants_require_vtop, offer->participants_require_vcap);
    empty_list(offer->participants_ban, offer->participants_ban_vtop, offer->participants_ban_vcap);
    empty_list(offer->require, offer->require_vtop, offer->require_vcap);
    empty_list(offer->bans, offer->bans_vtop, offer->bans_vcap);
    empty_list(offer->insurance_policies_accepted, offer->insurance_policies_accepted_vtop, offer->insurance_policies_accepted_vcap);
    empty_list(offer->insurance_policies_required, offer->insurance_policies_required_vtop, offer->insurance_policies_required_vcap);
    empty_list(offer->insurance_policies_applied, offer->insurance_policies_applied_vtop, offer->insurance_policies_applied_vcap);

    __int64 vault_mg = -1, account_mg = -1;
    bool have_offer = false, ended = false;
    std::string word;

    while (std::cin >> word) {
        if (word == "end") { ended = true; break; }
        if (word == "offer") {
            if (!(std::cin >> offer->id >> offer->gives_gold_milligram_value)) return malformed("bad offer");
            if (offer->gives_gold_milligram_value <= 0) return malformed("an offer must give gold");
            have_offer = true;
        } else if (word == "vault") {
            if (!(std::cin >> vault_mg) || vault_mg < 0) return malformed("bad vault");
        } else if (word == "account") {
            if (!(std::cin >> account_mg) || account_mg < 0) return malformed("bad account");
        } else if (word == "participant") {
            __int64 id = 0, natural = 0;
            if (!(std::cin >> id >> natural)) return malformed("bad participant");
            if (parties.count(id)) return malformed("participant given twice");
            Participant* p = natural ? create_person(market) : create_participant(market);
            p->id = id;
            simp_participant_vector_append(&market->participants, &market->participants_vtop, &market->participants_vcap, p);
            parties[id] = p;
        } else if (word == "offering" || word == "require") {
            __int64 id = 0;
            if (!(std::cin >> id) || !parties.count(id)) return malformed("unknown party");
            if (word == "offering")
                simp_vector_append(&offer->participants_offering, &offer->participants_offering_vtop, &offer->participants_offering_vcap, id);
            else
                simp_vector_append(&offer->participants_require, &offer->participants_require_vtop, &offer->participants_require_vcap, id);
        } else if (word == "ban") {
            __int64 who = 0, banned = 0;
            if (!(std::cin >> who >> banned) || !parties.count(who)) return malformed("bad ban");
            Participant* p = parties[who];
            simp_vector_append(&p->bans, &p->bans_vtop, &p->bans_vcap, banned);
        } else {
            return malformed("unknown word");
        }
    }

    if (!ended || !have_offer || vault_mg < 0 || account_mg < 0) return malformed("incomplete request");
    if (offer->participants_offering_vtop < 0 || offer->participants_require_vtop < 0)
        return malformed("an offer needs a payer and a payee");

    simp_offer_vector_append(&market->barter_system->offers, &market->barter_system->offers_vtop,
                             &market->barter_system->offers_vcap, offer);

    Vault* vault = new Vault();
    vault->gold_deposits = simp_gold_deposit_vector_create(4);
    vault->gold_deposits_vtop = -1;
    vault->gold_deposits_vcap = 4;
    Gold_Deposit* deposit = new Gold_Deposit();
    deposit->id = 1;
    deposit->gold_milligram_value = vault_mg;
    simp_gold_deposit_vector_append(&vault->gold_deposits, &vault->gold_deposits_vtop, &vault->gold_deposits_vcap, deposit);

    const __int64 gives = offer->gives_gold_milligram_value;

    if (!check_trade(create_trade_check(market, vault, offer->id))) {
        // check_trade answers yes or no. Ask which half refused, for the message.
        // An empty account in a small vault fails both; the payer needs to hear
        // about their own account.
        if (gives > vault_mg && gives > account_mg) std::printf("refused account %lld\n", (long long)(gives - account_mg));
        else if (gives > vault_mg) std::printf("refused vault %lld\n", (long long)(gives - vault_mg));
        else std::printf("refused structural\n");
        return 0;
    }

    const nomgr::TriggerVerdict own = nomgr::is_triggerable(
        nomgr::MarketState(), offer->id, {{1, account_mg}}, {{offer->id, gives}});
    if (!own.triggerable) {
        std::printf("refused account %lld\n", (long long)own.shortfall);
        return 0;
    }

    std::printf("clear\n");
    return 0;
}
